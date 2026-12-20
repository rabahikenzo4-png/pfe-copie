const API = process.env.API_URL ?? "http://127.0.0.1:8000";

/** Le navigateur ne parle qu'à Next : cookies HttpOnly, aucun CORS.
 *  /auth garde son chemin, sinon le cookie de session (Path=/auth) ne serait pas renvoyé. */
const config = {
  experimental: { proxyTimeout: 200_000 }, // LLM local sur CPU
  async rewrites() {
    return [
      { source: "/api/:chemin*", destination: `${API}/:chemin*` },
      { source: "/auth/:chemin*", destination: `${API}/auth/:chemin*` },
    ];
  },
};
export default config;
