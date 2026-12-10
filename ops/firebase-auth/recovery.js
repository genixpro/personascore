/** Firebase can reset a social account by creating its first password. Use the current account record to stop that. */
import { HttpsError } from "firebase-functions/v2/https";

/** Email blocking events can omit provider data, so read the account before permitting a reset. */
export async function checkPasswordRecovery(event, findUser) {
  if (event.emailType !== "PASSWORD_RESET") return;
  const email = event.data?.email ?? event.additionalUserInfo?.email;
  let user;
  if (email) {
    try {
      user = await findUser(email);
    } catch {
      // A missing account and a failed lookup both leave password delivery disabled.
    }
  }
  if (!user?.providerData.some(({ providerId }) => providerId === "password")) {
    throw new HttpsError("permission-denied", "Password recovery is unavailable.");
  }
}
