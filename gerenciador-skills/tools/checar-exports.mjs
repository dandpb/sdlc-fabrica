// Só mede a necessidade do "export" entre módulos internos. O símbolo pode ter uso local.
// O projeto usa caminhos relativos, sem aliases. Não há inspeção de consumidores externos.
import { globSync, readFileSync } from 'node:fs';
import { join, posix, sep } from 'node:path';
import { pathToFileURL } from 'node:url';
import { parseSync, Visitor } from 'rolldown/utils';

const roots = ['src', 'server', 'shared'];
const extensions = ['.ts', '.tsx', '.mts', '.cts', '.js', '.jsx', '.mjs', '.cjs'];
const all = Symbol('namespace');

function targets(file, request, files) {
  if (!request.startsWith('.')) return [];
  const base = posix.join(posix.dirname(file), request.split('?')[0]);
  const extension = posix.extname(base);
  const candidates = [base];
  if (!extension) {
    for (const ext of extensions) candidates.push(base + ext, base + '/index' + ext);
  } else if (['.js', '.jsx', '.mjs', '.cjs'].includes(extension)) {
    const stem = base.slice(0, -extension.length);
    candidates.push(stem + extension.replace('j', 't'), stem + '.tsx');
  }
  return candidates.filter(path => path !== file && files.has(path));
}

export function findUnusedExports(files, warn = console.warn) {
  const imports = new Map();
  const declarations = [];
  const uncertain = new Set();
  for (const [file, source] of files) {
    const parsed = parseSync(file, source);
    if (parsed.errors.length) throw new SyntaxError(`${file}: ${parsed.errors[0].message}`);

    function consume(request, name = all) {
      if (typeof request !== 'string') {
        uncertain.add(file);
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
    const constants = new Map();
    for (const statement of parsed.program.body) {
      if (statement.type !== 'VariableDeclaration' || statement.kind !== 'const') continue;
      for (const { id, init } of statement.declarations) {
        if (id.type === 'Identifier' && typeof init?.value === 'string') constants.set(id.name, init.value);
      }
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
      ImportExpression(node) { consume(node.source.value ?? constants.get(node.source.name)); },
      TSImportType(node) { consume(node.source.value); },
      TSExternalModuleReference(node) { consume(node.expression.value); },
      CallExpression(node) {
        if (node.callee.name === 'require') consume(node.arguments[0]?.value);
      },
    }).visit(parsed.program);
  }
  const unused = declarations.filter(({ file, name }) => {
    const names = imports.get(file);
    return !names?.has(all) && !names?.has(name);
  }).sort((a, b) => a.file.localeCompare(b.file) || a.line - b.line);
  if (uncertain.size) {
    warn(`Análise inconclusiva por importação calculada em ${[...uncertain].join(', ')}. ` +
      `Revisar manualmente: ${unused.map(d => d.file + ':' + d.name).join(', ') || 'nenhuma candidata'}.`);
    return [];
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
  else console.log(`${files.size} módulos. ${report.length} exportações sem importador interno.`, report.join(', '));
  process.exitCode = unused.length ? 1 : 0;
}
