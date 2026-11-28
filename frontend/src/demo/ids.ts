/** Fixed ids shared with the backend demo seed (backend/app/cli.py). */
const id = (prefix: number, n: number) => `${prefix}-0000-4000-8000-${String(n).padStart(12, "0")}`;

export const DEMO_RFQ = (n: number) => id(20000000, n);
export const DEMO_CUSTOMER = (n: number) => id(10000000, n);
