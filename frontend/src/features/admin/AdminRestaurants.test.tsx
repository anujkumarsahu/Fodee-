import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import AdminRestaurants from "./AdminRestaurants";

const mocks = vi.hoisted(() => ({ api: vi.fn(), list: vi.fn() }));

vi.mock("@/lib/api", () => mocks);

describe("AdminRestaurants", () => {
  beforeEach(() => {
    mocks.api.mockReset().mockImplementation(async (path: string, options?: { method?: string }) => {
      if (path === "/locations/cities/") return [{ id: 1, name: "Phoenix", slug: "phoenix" }];
      if (path === "/restaurants/" && options?.method === "POST") return { id: 42 };
      return {};
    });
    mocks.list.mockReset().mockImplementation(async (path: string) => {
      if (path.includes("role=customer")) return [{ id: 1, email: "customer@example.test", full_name: "Customer One", role: "customer" }];
      if (path.includes("role=restaurant_owner")) return [{ id: 2, email: "owner@example.test", full_name: "Owner Two", role: "restaurant_owner" }];
      return [];
    });
  });

  it("selects an existing user and submits their email for restaurant ownership", async () => {
    const user = userEvent.setup();
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><AdminRestaurants /></QueryClientProvider>);

    await user.click(await screen.findByRole("button", { name: /onboard food joint/i }));
    await screen.findByRole("option", { name: /customer@example\.test/i });

    await user.type(screen.getByLabelText("Name"), "New Food Joint");
    await user.type(screen.getByLabelText("Contact email"), "contact@example.test");
    await user.selectOptions(screen.getByLabelText("Owner account"), "owner@example.test");
    await user.type(screen.getByLabelText("Street address"), "1 Main Street");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(mocks.api).toHaveBeenCalledWith("/restaurants/", expect.objectContaining({
        method: "POST",
        body: expect.objectContaining({ owner_email: "owner@example.test" }),
      }));
    });
  });
});
