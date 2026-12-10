// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** A legacy link updates the address without changing the browser's resource identity. */

import { screen, waitFor } from "@testing-library/react";
import { Route, Routes, useLocation } from "react-router";
import { expect, it, vi } from "vitest";
import { api } from "@/general/frontend/backend_api/client";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { BrowserAddresses, useAddressParams } from "./addresses";

/** Show the internal resource and the address that users can share. */
function Address() {
  const { project, persona } = useAddressParams();
  const { pathname, search, hash } = useLocation();
  return <h1>{[project, persona, pathname + search + hash].join(" ")}</h1>;
}

it("replaces a legacy link with its stable resource name while retaining query and fragment", async () => {
  const resolve = vi.spyOn(api, "projectAddress").mockResolvedValue({
    project: { segment: "acme", id: "proj_acme" },
    resources: { persona: { segment: "head-of-product", id: "per_product" } },
  });
  try {
    renderWithProviders(
      <BrowserAddresses>
        <Routes>
          <Route path="/p/:project/personas/:persona" element={<Address />} />
        </Routes>
      </BrowserAddresses>,
      { path: "/p/proj_acme/personas/per_product?tab=research#findings" },
    );
    await waitFor(() =>
      expect(screen.getByRole("heading").textContent).toBe(
        "proj_acme per_product /p/acme/personas/head-of-product?tab=research#findings",
      ),
    );
  } finally {
    resolve.mockRestore();
  }
});
