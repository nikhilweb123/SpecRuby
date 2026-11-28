/** Browser-local demo database (localStorage). Replaced module by module by the real API from Phase 4 on. */
import { DEMO_DB_VERSION, buildSeed } from "./seed";
import type { AuditEntry, DemoDb } from "./types";

const KEY = "specruby.demo.db";
let db: DemoDb | null = null;
let actor = "System";

function load(): DemoDb {
  try {
    const raw = localStorage.getItem(KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as DemoDb;
      if (parsed.version === DEMO_DB_VERSION) return parsed;
    }
  } catch {
    // corrupted or unavailable storage → fall back to a fresh seed
  }
  return buildSeed();
}

export function getDb(): DemoDb {
  if (!db) {
    db = load();
    save();
  }
  return db;
}

export function save(): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(db));
  } catch {
    // storage full / disabled: keep working in memory
  }
}

export function replaceDb(next: DemoDb): void {
  db = next;
  save();
}

export function resetDemoDb(): void {
  replaceDb(buildSeed());
}

export function setActor(name: string): void {
  actor = name;
}

export function audit(action: string, entity: string, entityLabel: string, detail: string): void {
  const entry: AuditEntry = {
    id: newId("a"),
    at: new Date().toISOString(),
    actor,
    action,
    entity,
    entity_label: entityLabel,
    detail,
  };
  getDb().audit.unshift(entry);
}

export function newId(prefix: string): string {
  return `${prefix}-${Date.now().toString(36)}${Math.random().toString(36).slice(2, 7)}`;
}

export class DemoError extends Error {
  constructor(
    message: string,
    readonly code = "DEMO_ERROR",
  ) {
    super(message);
    this.name = "DemoError";
  }
}

/** Small artificial latency so loading states are exercised like a real network. */
export function respond<T>(value: T, ms = 120): Promise<T> {
  save();
  const copy = structuredClone(value);
  return new Promise((resolve) => setTimeout(() => resolve(copy), import.meta.env.MODE === "test" ? 0 : ms));
}

export function fail(message: string, code?: string): Promise<never> {
  return Promise.reject(new DemoError(message, code));
}
