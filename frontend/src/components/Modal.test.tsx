import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { Modal } from "./ui";

function Host() {
  const [v, setV] = useState("");
  return <Modal open title="T" onClose={() => undefined}><input aria-label="name" value={v} onChange={(e) => setV(e.target.value)} /></Modal>;
}

describe("Modal", () => {
  it("keeps focus in the field while the parent re-renders on every keystroke", async () => {
    render(<Host />);
    const input = screen.getByLabelText("name");
    await userEvent.type(input, "abc");
    expect(input).toHaveValue("abc");
    expect(input).toHaveFocus();
  });
});
