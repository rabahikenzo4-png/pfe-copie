import { randomBytes } from "node:crypto";
import { expect, Page, test } from "@playwright/test";
import { iam } from "./comptes";

// Compte réservé aux tests : il reçoit un mot de passe, est révoqué puis réactivé.
const CIBLE = { sub: "u-prd-07", login: "o.djebbar", nom: "Omar Djebbar" };

test.beforeAll(async ({ request }) => {
  const etat = (await request.post("/auth/demo/session", { data: { sub: "u-dir-01" } })).status();
  expect(etat, "le sélecteur de démonstration exige SGA_ENV=dev").toBe(204);
  const llm = await (await request.get("/api/etat-llm")).json();
  expect(llm.mode, "arrêter l'API en cours : les tests exigent le mode mock").toBe("mock");
});

async function ouvrir(page: Page, sub: string) {
  expect((await page.request.post("/auth/demo/session", { data: { sub } })).status()).toBe(204);
  await page.goto("/");
}

async function demander(page: Page, question: string) {
  const champ = page.getByRole("textbox", { name: "Question pour le Copilot" });
  await champ.fill(question);
  await champ.press("Enter");
}

const QUESTIONS = [
  { famille: "DIR", sub: "u-dir-01", question: "Combien de clients par segment ?", attendu: "Résultat" },
  { famille: "MKT", sub: "u-mkt-02", question: "Combien de clients par segment ?", attendu: "Résultat" },
  { famille: "PRD", sub: "u-prd-01", question: "Quel est le taux de détention de l'épargne ?", attendu: "Résultat" },
  { famille: "DAT", sub: "u-dat-01", question: "Combien de clients sont actifs dans chaque tranche d'âge ?", attendu: "Résultat" },
  { famille: "AUD", sub: "u-aud-01", question: "Que prévoit la politique de révocation des accès ?", attendu: "Extraits de documents" },
];

for (const q of QUESTIONS) {
  test(`${q.famille} : une question obtient une réponse auditée`, async ({ page }) => {
    await ouvrir(page, q.sub);
    await demander(page, q.question);
    const reponse = page.locator(".msg-assistant");
    await expect(reponse.getByText(q.attendu, { exact: true })).toBeVisible();
    await expect(reponse.getByText(/Audit n° \d+/)).toBeVisible();
  });
}

test("un refus s'explique, et la fenêtre rend le focus", async ({ page }) => {
  await ouvrir(page, "u-prd-01");
  await demander(page, "Quelle est l'appétence moyenne pour le crédit moto ?");
  await expect(page.getByText("Demande refusée")).toBeVisible();
  const pourquoi = page.getByRole("button", { name: "Pourquoi ce refus ?" });
  await pourquoi.click();
  const fenetre = page.getByRole("dialog", { name: "Pourquoi ce refus ?" });
  await expect(fenetre).toBeVisible();
  await expect(fenetre.getByRole("button", { name: "Fermer" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(fenetre).toBeHidden();
  await expect(pourquoi).toBeFocused();
});

test.describe("compte de test : mot de passe puis révocation", () => {
  const motDePasse = `E2e-${randomBytes(18).toString("base64url")}`; // tiré à chaque lancement, jamais écrit

  test.beforeAll(() => {
    try { iam(["reactiver", CIBLE.login, "--motif", "reprise des tests"]); } catch { /* déjà actif */ }
    iam(["mot-de-passe", CIBLE.login, "--depuis-stdin"], `${motDePasse}\n`);
  });
  test.afterAll(() => {
    try { iam(["reactiver", CIBLE.login, "--motif", "fin des tests"]); } catch { /* jamais révoqué */ }
  });

  async function saisir(page: Page, secret: string) {
    await page.goto("/connexion");
    await page.getByLabel("Identifiant").fill(CIBLE.login);
    await page.getByLabel("Mot de passe", { exact: true }).fill(secret);
    await page.getByRole("button", { name: "Se connecter" }).click();
  }

  test("un mauvais mot de passe est refusé", async ({ page }) => {
    await saisir(page, "pas-le-bon-mot-de-passe");
    await expect(page.locator(".login-error-box")).toBeVisible();
  });

  test("l'audit révoque : la session ouverte et la reconnexion sont refusées", async ({ page, browser }) => {
    await saisir(page, motDePasse);
    await expect(page.locator(".user-chip")).toContainText(CIBLE.nom);

    const audit = await browser.newPage();
    await ouvrir(audit, "u-aud-01");
    await audit.goto("/audit/comptes");
    await audit.getByRole("row", { name: CIBLE.login }).getByRole("button", { name: "Révoquer" }).click();
    const fenetre = audit.getByRole("dialog");
    await fenetre.getByRole("textbox").fill("test de bout en bout");
    await fenetre.getByRole("button", { name: "Révoquer et bloquer" }).click();
    await expect(audit.getByRole("row", { name: CIBLE.login })).toContainText("Bloqué");
    await audit.close();

    await page.goto("/mes-questions");
    await expect(page).toHaveURL(/\/connexion/);
    await saisir(page, motDePasse);
    await expect(page.locator(".login-error-box")).toBeVisible();
  });
});
