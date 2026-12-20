// Só mede a necessidade do "export" entre módulos internos. O símbolo pode ter uso local.
// O projeto usa caminhos relativos, sem aliases. Não há inspeção de consumidores externos.
import { globSync, readFileSync } from 'node:fs';
import { join, posix, sep } from 'node:path';
import { pathToFileURL } from 'node:url';
import { parseSync, Visitor } from 'rolldown/utils';

const roots = ['src', 'server', 'shared'];
const extensions = ['.ts', '.tsx', '.mts', '.cts', '.js', '.jsx', '.mjs', '.cjs'];
const all = Symbol('namespace');
const replacements = new Map([
  ['.js', ['.ts', '.tsx']], ['.jsx', ['.tsx']], ['.mjs', ['.mts']], ['.cjs', ['.cts']],
]);

function targets(file, request, files) {
  if (!request.startsWith('.')) return [];
  const base = posix.join(posix.dirname(file), request.split('?')[0]);
  const extension = posix.extname(base);
  const candidates = [base];
  if (!extension) {
    for (const ext of extensions) candidates.push(base + ext, base + '/index' + ext);
  } else if (replacements.has(extension)) {
    const stem = base.slice(0, -extension.length);
    for (const ext of replacements.get(extension)) candidates.push(stem + ext);
  }
  return candidates.filter(path => path !== file && files.has(path));
}

// null representa um fragmento cujo valor só se conhece em execução.
function fragments(node, constants) {
  if (!node) return [null];
  if (typeof node.value === 'string') return [node.value];
  if (node.type === 'Identifier') return [constants(node)];
  if (node.type === 'BinaryExpression' && node.operator === '+') {
    return [...fragments(node.left, constants), ...fragments(node.right, constants)];
  }
  if (node.type === 'TemplateLiteral') {
    return node.quasis.flatMap((part, i) => i
      ? [...fragments(node.expressions[i - 1], constants), part.value.cooked]
      : [part.value.cooked]);
  }
  return [null];
}

// Registre primeiro os vínculos do bloco inteiro, inclusive os declarados após o uso.
// Parâmetros e variáveis mutáveis ocultam a constante apenas no escopo correspondente.
function scopedConstants(program) {
  const scopes = [{ names: new Map(), fn: true }];
  const uses = new Map();
  const current = () => scopes.at(-1);
  function bind(id, value = null, scope = current()) {
    if (!id) return;
    if (id.type === 'Identifier') scope.names.set(id.name, value);
    if (id.type === 'ObjectPattern') id.properties.forEach(p => bind(p.value ?? p.argument, null, scope));
    if (id.type === 'ArrayPattern') id.elements.forEach(item => bind(item, null, scope));
    if (id.type === 'RestElement') bind(id.argument, null, scope);
    if (id.type === 'AssignmentPattern') bind(id.left, null, scope);
    if (id.type === 'TSParameterProperty') bind(id.parameter, null, scope);
  }
  function enter(node) {
    if (node.type === 'FunctionDeclaration' || node.type === 'ClassDeclaration') bind(node.id);
    scopes.push({ names: new Map(), parent: current(), fn: !!node.params || node.type === 'StaticBlock' });
    if (node.id) bind(node.id);
    if (node.param) bind(node.param);
    node.params?.forEach(param => bind(param));
  }
  const visitor = {
    Identifier(node) { uses.set(node.start, current()); },
    VariableDeclaration(node) {
      const scope = node.kind === 'var' ? scopes.findLast(item => item.fn) : current();
      for (const { id, init } of node.declarations) {
        const literal = node.kind === 'const' && typeof init?.value === 'string';
        bind(id, literal ? init.value : null, scope);
      }
    },
  };
  for (const kind of ['BlockStatement', 'StaticBlock', 'CatchClause', 'SwitchStatement',
    'ForStatement', 'ForOfStatement', 'ForInStatement', 'FunctionDeclaration',
    'FunctionExpression', 'ArrowFunctionExpression', 'ClassDeclaration', 'ClassExpression']) {
    visitor[kind] = enter;
    visitor[kind + ':exit'] = () => { scopes.pop(); };
  }
  new Visitor(visitor).visit(program);
  return id => {
    for (let scope = uses.get(id.start); scope; scope = scope.parent) {
      if (scope.names.has(id.name)) return scope.names.get(id.name);
    }
    return null;
  };
}

function possibleTarget(file, prefix, suffix) {
  const base = prefix ? posix.join(posix.dirname(file), prefix).replace(/^\.\//, '') : '';
  return path => {
    if (path === file) return false;
    const ext = posix.extname(path);
    const stem = path.slice(0, -ext.length);
    const names = [path, stem, stem.replace(/\/index$/, '')];
    for (const [alias, targets] of replacements) if (targets.includes(ext)) names.push(stem + alias);
    return names.some(name => name.startsWith(base) && name.endsWith(suffix) &&
      name.length >= base.length + suffix.length);
  };
}

export function findUnusedExports(files, warn = console.warn) {
  const imports = new Map();
  const declarations = [];
  const uncertain = new Map();
  for (const [file, source] of files) {
    const parsed = parseSync(file, source);
    if (parsed.errors.length) throw new SyntaxError(`${file}: ${parsed.errors[0].message}`);

    function consume(request, name = all) {
      if (typeof request !== 'string') {
        uncertain.set(file, [() => true]);
        return;
      }
      for (const target of targets(file, request, files)) {
        if (!imports.has(target)) imports.set(target, new Set());
        imports.get(target).add(name);
      }
    }
    const namespaces = new Map();
    const handled = new Set();
    for (const { moduleRequest, entries } of parsed.module.staticImports) {
      for (const { importName, localName } of entries) {
        if (importName.kind === 'NamespaceObject') {
          namespaces.set(localName.value, moduleRequest.value);
          handled.add(localName.start);
        } else if (importName.kind !== 'Default') consume(moduleRequest.value, importName.name ?? all);
      }
    }
    // Uma reexportação pode encaminhar nomes indiretamente.
    for (const { entries } of parsed.module.staticExports) {
      for (const { moduleRequest, importName, exportName } of entries) {
        if (moduleRequest) {
          consume(moduleRequest.value, importName.name ?? all);
        } else if (exportName.kind === 'Name' && exportName.name !== 'default'
          && roots.includes(file.split('/')[0])) {
          const line = source.slice(0, exportName.start).split('\n').length;
          declarations.push({ file, name: exportName.name, line });
        }
      }
    }
    function member(object, key) {
      if (object.type !== 'Identifier' || !namespaces.has(object.name)) return;
      handled.add(object.start);
      consume(namespaces.get(object.name), typeof key === 'string' ? key : all);
    }
    const constants = scopedConstants(parsed.program);
    function dynamic(node) {
      const parts = fragments(node, constants);
      // Uma interpolação na query do Vite não altera o módulo.
      const query = parts.findIndex(part => part?.includes('?'));
      if (query >= 0) parts.splice(query, parts.length - query, parts[query].split('?')[0]);
      const unknown = parts.indexOf(null);
      if (unknown < 0) return consume(parts.join(''));
      const prefix = parts.slice(0, unknown).join('');
      if (prefix && !prefix.startsWith('.')) return;
      const suffix = parts.slice(parts.lastIndexOf(null) + 1).join('');
      if (!uncertain.has(file)) uncertain.set(file, []);
      uncertain.get(file).push(possibleTarget(file, prefix, suffix));
    }
    new Visitor({
      MemberExpression(node) {
        member(node.object, node.computed ? node.property.value : node.property.name);
      },
      TSQualifiedName(node) { member(node.left, node.right.name); },
      Identifier(node) {
        // O namespace inteiro pode escapar por argumento, destructuring ou reexportação.
        if (namespaces.has(node.name) && !handled.has(node.start)) consume(namespaces.get(node.name));
      },
      ImportExpression(node) { dynamic(node.source); },
      TSImportType(node) { consume(node.source.value); },
      TSExternalModuleReference(node) { consume(node.expression.value); },
      CallExpression(node) {
        if (node.callee.name === 'require') dynamic(node.arguments[0]);
      },
    }).visit(parsed.program);
  }
  const unused = declarations.filter(({ file, name }) => {
    const names = imports.get(file);
    return !names?.has(all) && !names?.has(name);
  }).sort((a, b) => a.file.localeCompare(b.file) || a.line - b.line);
  if (uncertain.size) {
    const possible = [...uncertain.values()].flat();
    const pending = new Set(unused.filter(d => possible.some(matches => matches(d.file))));
    warn(`Análise inconclusiva por importação calculada em ${[...uncertain.keys()].join(', ')}. ` +
      `Revisar manualmente: ${[...pending].map(d => d.file + ':' + d.name).join(', ') || 'nenhuma candidata'}.`);
    return unused.filter(d => !pending.has(d));
  }
  return unused;
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  const cwd = join(import.meta.dirname, '..');
  const files = new Map();
  for (const pattern of [...roots, 'tests', 'tools'].map(folder => folder + '/**/*').concat('*.config.*')) {
    for (const path of globSync(pattern, { cwd })) {
      if (extensions.includes(posix.extname(path)) && !path.endsWith('.d.ts')) {
        files.set(path.split(sep).join('/'), readFileSync(join(cwd, path), 'utf8'));
      }
    }
  }
  if (!files.size) throw new Error('Nenhum módulo encontrado.');
  const warnings = [];
  const unused = findUnusedExports(files, message => warnings.push(message));
  const report = unused.map(({ file, line, name }) => `${file}:${line} ${name}`);
  if (warnings.length) console.log('AVISO:', warnings.join(' '));
  console.log(`${files.size} módulos. ${report.length} exportações sem importador interno.`, report.join(', '));
  process.exitCode = unused.length ? 1 : 0;
}
