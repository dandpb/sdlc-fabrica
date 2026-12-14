/** Cada servidor de teste enxerga apenas os perfis da sua pasta temporária. */
export function ambienteIsolado(home: string) {
  const env = { ...process.env };
  for (const key of Object.keys(env)) {
    if (/^(SKILLS_|CODEX_HOME$|CLAUDE_CONFIG_DIR$|GEMINI_CLI_HOME$|MINIMAX_HOME$)/i.test(key)) delete env[key];
  }
  return { ...env, HOME: home, USERPROFILE: home, SKILLS_HOME: home, SKILLS_PROBE_NATIVE: '0' };
}
