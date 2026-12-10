// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * The sign-in page: the one action works, a failure is announced, and the page says who handles the password.
 */
import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { SignInPage } from "./SignInPage";

describe("SignInPage", () => {
  it("reports a press of the Google button to its owner", async () => {
    const onSignIn = vi.fn<(provider: string) => void>();
    const { user } = renderWithProviders(
      <SignInPage providers={["google"]} onSignIn={onSignIn} busy={null} error={null} />,
    );
    await user.click(screen.getByRole("button", { name: "Continue with Google" }));
    expect(onSignIn, "pressing 'Continue with Google' should call onSignIn for Google").toHaveBeenCalledWith("google");
  });

  it("announces a sign-in error as an alert", () => {
    renderWithProviders(
      <SignInPage providers={["google"]} onSignIn={() => {}} busy={null} error="Google sign-in was cancelled." />,
    );
    expect(screen.getByRole("alert").textContent, "the error passed in should be shown in a role=alert").toBe(
      "Google sign-in was cancelled.",
    );
  });

  it("tells the visitor the provider handles their password", () => {
    renderWithProviders(<SignInPage providers={["google"]} onSignIn={() => {}} busy={null} error={null} />);
    expect(
      screen.getByText(/Sign-in is secured by Firebase/),
      "the security note should say the password stays with the provider",
    ).toBeTruthy();
  });

  it("holds the other provider's button while one sign-in window is open", () => {
    renderWithProviders(
      <SignInPage providers={["microsoft", "google"]} onSignIn={() => {}} busy="microsoft" error={null} />,
    );
    expect(
      screen.getByRole("button", { name: "Continue with Google" }).hasAttribute("disabled"),
      "Google should wait while Microsoft's window is open, so two pop-ups cannot race",
    ).toBe(true);
    expect(
      screen.getByRole("button", { name: /Waiting for Microsoft/ }),
      "the open provider's button should say it is waiting",
    ).toBeTruthy();
  });
});
