/** The reset hook controls Firebase's public endpoint as well as the app's form. */
import { equal, rejects } from "node:assert/strict";
import { test } from "node:test";
import { checkPasswordRecovery } from "./recovery.js";

const email = "test@example.test";
const reset = { emailType: "PASSWORD_RESET", additionalUserInfo: { email } };

test("password reset cannot introduce a password for a social-only account", async () => {
  await rejects(
    checkPasswordRecovery(reset, async () => ({ providerData: [{ providerId: "google.com" }] })),
    { code: "permission-denied" },
  );
});

test("password reset uses Firebase's current provider record for an enrolled account", async () => {
  equal(await checkPasswordRecovery(reset, async (address) => {
    equal(address, email);
    return { providerData: [{ providerId: "microsoft.com" }, { providerId: "password" }] };
  }), undefined);
});

test("password reset requires a known provider record", async () => {
  await rejects(checkPasswordRecovery(reset, async () => { throw new Error("Firebase unavailable"); }),
    { code: "permission-denied" });
});

test("the reset policy leaves other email actions alone", async () => {
  equal(await checkPasswordRecovery({ emailType: "EMAIL_SIGN_IN" }, async () => {
    throw new Error("Email sign-in must not look up providers");
  }), undefined);
});
