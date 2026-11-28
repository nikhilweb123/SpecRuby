import { createColumnHelper } from "@tanstack/react-table";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { DataTable } from "./DataTable";
import { Field, Input } from "./Form";
import { Modal } from "./Modal";
import { Tabs } from "./Tabs";

describe("Modal", () => {
  it("moves focus inside, closes on Escape, and returns focus", async () => {
    const user = userEvent.setup();
    function Harness() {
      const [open, setOpen] = useState(false);
      return (
        <>
          <button onClick={() => setOpen(true)}>Open</button>
          <Modal open={open} onClose={() => setOpen(false)} title="Edit machine">
            <input aria-label="Name" />
          </Modal>
        </>
      );
    }
    render(<Harness />);
    const opener = screen.getByRole("button", { name: "Open" });
    await user.click(opener);
    expect(screen.getByRole("dialog", { name: "Edit machine" })).toBeInTheDocument();
    expect(screen.getByLabelText("Name")).toHaveFocus();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(opener).toHaveFocus();
  });
});

describe("Tabs", () => {
  it("supports arrow-key navigation", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<Tabs tabs={[{ id: "a", label: "A" }, { id: "b", label: "B" }, { id: "c", label: "C" }]} active="a" onChange={onChange} />);
    screen.getByRole("tab", { name: "A" }).focus();
    await user.keyboard("{ArrowRight}");
    expect(onChange).toHaveBeenLastCalledWith("b");
    expect(screen.getByRole("tab", { name: "B" })).toHaveFocus();
    await user.keyboard("{End}");
    expect(onChange).toHaveBeenLastCalledWith("c");
    expect(screen.getByRole("tab", { name: "A" })).toHaveAttribute("aria-selected", "true");
  });
});

describe("Field", () => {
  it("links label, hint and error to the control", () => {
    render(
      <Field label="Hourly rate" error="Enter the hourly rate" required>
        <Input />
      </Field>,
    );
    const input = screen.getByLabelText(/Hourly rate/);
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(input).toBeRequired();
    expect(input).toHaveAccessibleDescription("Enter the hourly rate");
  });
});

describe("DataTable", () => {
  type Row = { name: string; rate: number };
  const col = createColumnHelper<Row>();
  const columns = [col.accessor("name", { header: "Name" }), col.accessor("rate", { header: "Rate" })];
  const data: Row[] = Array.from({ length: 12 }, (_, i) => ({ name: `Machine ${String(i + 1).padStart(2, "0")}`, rate: (i * 7) % 12 }));

  it("sorts by a column and paginates", async () => {
    const user = userEvent.setup();
    render(<DataTable data={data} columns={columns} pageSize={5} />);
    expect(screen.getByText("Page 1 of 3 · 12 rows")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Rate/ }));
    const firstCell = () => within(screen.getAllByRole("row")[1]!).getAllByRole("cell")[1]!;
    // TanStack sorts numeric columns descending on the first click
    expect(firstCell()).toHaveTextContent("11");
    expect(screen.getByRole("columnheader", { name: /Rate/ })).toHaveAttribute("aria-sort", "descending");
    await user.click(screen.getByRole("button", { name: /Rate/ }));
    expect(firstCell()).toHaveTextContent("0");
    expect(screen.getByRole("columnheader", { name: /Rate/ })).toHaveAttribute("aria-sort", "ascending");
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByText("Page 2 of 3 · 12 rows")).toBeInTheDocument();
  });

  it("shows the empty state", () => {
    render(<DataTable data={[]} columns={columns} emptyTitle="No machines yet" />);
    expect(screen.getByText("No machines yet")).toBeInTheDocument();
  });
});
