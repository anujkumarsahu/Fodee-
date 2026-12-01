import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { Modal } from "./ui";

function ModalForm() {
  const [value, setValue] = useState("");
  const [open, setOpen] = useState(true);
  return (
    <Modal open={open} title="Test form" onClose={() => setOpen(false)}>
      <input aria-label="Name" value={value} onChange={(event) => setValue(event.target.value)} />
    </Modal>
  );
}

describe("Modal", () => {
  it("keeps input focus while the parent rerenders", async () => {
    const user = userEvent.setup();
    render(<ModalForm />);

    const input = screen.getByRole("textbox", { name: "Name" });
    await user.click(input);
    await user.type(input, "Sam");

    expect(input).toHaveValue("Sam");
    expect(input).toHaveFocus();
  });
});
