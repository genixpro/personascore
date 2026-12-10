/** Firebase owns credential transport and email action codes. These helpers bind actions to the current account. */
import type { Auth, User } from "firebase/auth";
import type { SignInProvider } from "./SignInPage";

/** Minimum length for password creation. Firebase also enforces this on the service. */
export const PASSWORD_MIN_LENGTH = 15;

/** Count Unicode code points, the unit used by the password length policy. */
export function hasMinimumPasswordLength(password: string) {
  return Array.from(password).length >= PASSWORD_MIN_LENGTH;
}

/** A same-origin continuation keeps verification on the app or an invitation, without forwarding query strings. */
export function emailActionSettings() {
  const url = new URL(window.location.origin);
  url.pathname = window.location.pathname;
  return { url: url.href };
}

/** The provider identifier suitable for a fresh sign-in before adding a password. */
export function passwordLinkProvider(user: User): SignInProvider | null {
  if (!user.email || !user.emailVerified || user.providerData.some((entry) => entry.providerId === "password")) {
    return null;
  }
  if (user.providerData.some((entry) => entry.providerId === "google.com")) return "google";
  return user.providerData.some((entry) => entry.providerId === "microsoft.com") ? "microsoft" : null;
}

/** Reuse the account picker for both sign-in and reauthentication. */
export async function popupProvider(provider: SignInProvider) {
  const { GoogleAuthProvider, OAuthProvider } = await import("firebase/auth");
  if (provider === "google") return new GoogleAuthProvider();
  const microsoft = new OAuthProvider("microsoft.com");
  microsoft.setCustomParameters({ prompt: "select_account" });
  return microsoft;
}

/** Link a password to the verified email of the same freshly authenticated Firebase user. */
export async function addPassword(auth: Auth, user: User, password: string) {
  const provider = passwordLinkProvider(user);
  if (!provider || !hasMinimumPasswordLength(password)) throw new Error("Password setup is unavailable");
  const { EmailAuthProvider, linkWithCredential, reauthenticateWithPopup, reload } = await import("firebase/auth");
  const result = await reauthenticateWithPopup(user, await popupProvider(provider));
  await reload(user);
  // Reauthentication checks UID. Reload also checks that the email is still verified and has no password.
  if (
    auth.currentUser?.uid !== user.uid ||
    result.user.uid !== user.uid ||
    !passwordLinkProvider(user) ||
    !user.email
  ) {
    throw new Error("Account changed during password setup");
  }
  // The current SDK uses accounts:signUp with the ID token for this link, compatible with email privacy.
  await linkWithCredential(user, EmailAuthProvider.credential(user.email, password));
}
