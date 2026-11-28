import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useEffect, useState } from "react";

import { Button } from "../../components/ui/Button";
import { Checkbox, Field, Input, Select, Textarea } from "../../components/ui/Form";
import { Modal } from "../../components/ui/Modal";
import { createCustomer, createRfq, listCustomers, updateRfq } from "../../demo/service";
import type { Customer, PartFamily, Rfq } from "../../demo/types";
import { useAppMutation } from "../../lib/mutation";

export const PART_FAMILIES: { value: PartFamily; label: string }[] = [
  { value: "shaft", label: "Shaft" },
  { value: "flange", label: "Flange" },
  { value: "housing", label: "Housing / block" },
  { value: "bracket", label: "Bracket" },
  { value: "bush", label: "Bush" },
  { value: "other", label: "Other" },
];

/** "500, 1000" → [500, 1000]; returns null when any entry is not a positive whole number. */
export function parseQuantities(text: string): number[] | null {
  const parts = text.split(/[,\s]+/).filter(Boolean);
  if (parts.length === 0) return null;
  const values = parts.map(Number);
  return values.every((v) => Number.isInteger(v) && v > 0) ? [...new Set(values)].sort((a, b) => a - b) : null;
}

export function CustomerModal({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: (c: Customer) => void }) {
  const empty = { name: "", code: "", city: "", contact_name: "", contact_email: "", is_premium: false };
  const [form, setForm] = useState(empty);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const mutation = useAppMutation(createCustomer, {
    success: (c) => `Customer ${c.name} added`,
    onSuccess: (c) => {
      onCreated(c);
      setForm(empty);
      onClose();
    },
  });

  function submit(e: FormEvent) {
    e.preventDefault();
    const next: Record<string, string> = {};
    if (form.name.trim().length < 2) next.name = "Enter the customer name";
    if (!/^[A-Za-z0-9-]{2,10}$/.test(form.code)) next.code = "2–10 letters, digits or hyphens";
    if (form.contact_email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.contact_email)) next.contact_email = "Enter a valid email";
    setErrors(next);
    if (!Object.keys(next).length) mutation.mutate({ ...form, code: form.code.toUpperCase() });
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Add customer"
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="customer-form" loading={mutation.isPending}>Add customer</Button>
        </>
      }
    >
      <form id="customer-form" onSubmit={submit} className="grid gap-4 sm:grid-cols-2" noValidate>
        <Field label="Customer name" required error={errors.name} className="sm:col-span-2">
          <Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
        </Field>
        <Field label="Code" required error={errors.code} hint="Short reference, e.g. KDS">
          <Input value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} />
        </Field>
        <Field label="City">
          <Input value={form.city} onChange={(e) => setForm({ ...form, city: e.target.value })} />
        </Field>
        <Field label="Contact name">
          <Input value={form.contact_name} onChange={(e) => setForm({ ...form, contact_name: e.target.value })} />
        </Field>
        <Field label="Contact email" error={errors.contact_email}>
          <Input type="email" value={form.contact_email} onChange={(e) => setForm({ ...form, contact_email: e.target.value })} />
        </Field>
        <div className="sm:col-span-2">
          <Checkbox label="Premium customer (customer-specific quotation format)" checked={form.is_premium} onChange={(e) => setForm({ ...form, is_premium: e.target.checked })} />
        </div>
      </form>
    </Modal>
  );
}

type RfqFormValues = { customer_id: string; part_name: string; part_number: string; part_revision: string; part_family: PartFamily; quantities: string; due_date: string; notes: string };

function toForm(rfq?: Rfq): RfqFormValues {
  return rfq
    ? { customer_id: rfq.customer_id, part_name: rfq.part_name, part_number: rfq.part_number, part_revision: rfq.part_revision, part_family: rfq.part_family, quantities: rfq.quantities.join(", "), due_date: rfq.due_date, notes: rfq.notes }
    : { customer_id: "", part_name: "", part_number: "", part_revision: "A", part_family: "other", quantities: "", due_date: "", notes: "" };
}

/** Create (no rfq) or edit (rfq given) an RFQ. */
export function RfqFormModal({ open, onClose, rfq, onSaved }: { open: boolean; onClose: () => void; rfq?: Rfq; onSaved?: (rfq: Rfq) => void }) {
  const customers = useQuery({ queryKey: ["customers"], queryFn: listCustomers });
  const [form, setForm] = useState<RfqFormValues>(() => toForm(rfq));
  const [errors, setErrors] = useState<Partial<Record<keyof RfqFormValues, string>>>({});
  const [customerOpen, setCustomerOpen] = useState(false);

  useEffect(() => {
    if (open) {
      setForm(toForm(rfq));
      setErrors({});
    }
  }, [open, rfq]);

  const mutation = useAppMutation(
    (values: RfqFormValues) => {
      const payload = { ...values, quantities: parseQuantities(values.quantities) ?? [] };
      return rfq ? updateRfq(rfq.id, payload) : createRfq(payload);
    },
    {
      success: (r) => (rfq ? "RFQ updated" : `${r.rfq_number} created`),
      onSuccess: (r) => {
        onClose();
        onSaved?.(r);
      },
    },
  );

  const set = <K extends keyof RfqFormValues>(key: K, value: RfqFormValues[K]) => setForm((f) => ({ ...f, [key]: value }));

  function submit(e: FormEvent) {
    e.preventDefault();
    const next: typeof errors = {};
    if (!form.customer_id) next.customer_id = "Choose a customer";
    if (form.part_name.trim().length < 2) next.part_name = "Enter the part name";
    if (!form.part_number.trim()) next.part_number = "Enter the customer part number";
    if (!parseQuantities(form.quantities)) next.quantities = "Whole numbers separated by commas, e.g. 500, 1000";
    if (!form.due_date) next.due_date = "Choose the quotation due date";
    setErrors(next);
    if (!Object.keys(next).length) mutation.mutate(form);
  }

  return (
    <>
      <Modal
        open={open && !customerOpen}
        onClose={onClose}
        size="lg"
        title={rfq ? `Edit ${rfq.rfq_number}` : "New RFQ"}
        description={rfq ? undefined : "Register the enquiry. Drawings are uploaded on the next screen."}
        footer={
          <>
            <Button variant="secondary" onClick={onClose}>Cancel</Button>
            <Button type="submit" form="rfq-form" loading={mutation.isPending}>{rfq ? "Save changes" : "Create RFQ"}</Button>
          </>
        }
      >
        <form id="rfq-form" onSubmit={submit} className="grid gap-4 sm:grid-cols-2" noValidate>
          <div className="sm:col-span-2">
            <Field label="Customer" required error={errors.customer_id}>
              <Select
                value={form.customer_id}
                onChange={(e) => set("customer_id", e.target.value)}
                placeholder="Select a customer…"
                options={(customers.data ?? []).map((c) => ({ value: c.id, label: c.name }))}
                disabled={Boolean(rfq)}
              />
            </Field>
            {!rfq && (
              <button type="button" onClick={() => setCustomerOpen(true)} className="mt-1 text-xs font-medium text-navy-700 hover:underline">
                + Add a new customer
              </button>
            )}
          </div>
          <Field label="Part name" required error={errors.part_name}>
            <Input value={form.part_name} onChange={(e) => set("part_name", e.target.value)} placeholder="e.g. Coupling flange" />
          </Field>
          <Field label="Part family" hint="Used to suggest a process-plan template">
            <Select value={form.part_family} onChange={(e) => set("part_family", e.target.value as PartFamily)} options={PART_FAMILIES} />
          </Field>
          <Field label="Customer part number" required error={errors.part_number}>
            <Input value={form.part_number} onChange={(e) => set("part_number", e.target.value)} />
          </Field>
          <Field label="Drawing revision">
            <Input value={form.part_revision} onChange={(e) => set("part_revision", e.target.value)} />
          </Field>
          <Field label="Quantities" required error={errors.quantities} hint="One or more batch quantities for price breaks">
            <Input value={form.quantities} onChange={(e) => set("quantities", e.target.value)} placeholder="500, 1000" inputMode="numeric" />
          </Field>
          <Field label="Quotation due date" required error={errors.due_date}>
            <Input type="date" value={form.due_date} onChange={(e) => set("due_date", e.target.value)} />
          </Field>
          <Field label="Notes" className="sm:col-span-2">
            <Textarea value={form.notes} onChange={(e) => set("notes", e.target.value)} placeholder="Annual volume, customer requirements, special processes…" />
          </Field>
        </form>
      </Modal>
      <CustomerModal open={customerOpen} onClose={() => setCustomerOpen(false)} onCreated={(c) => set("customer_id", c.id)} />
    </>
  );
}
