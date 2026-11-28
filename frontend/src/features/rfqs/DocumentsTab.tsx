import { useQuery } from "@tanstack/react-query";
import { Download, FileText, Trash2, Upload } from "lucide-react";
import { type ChangeEvent, type DragEvent, useRef, useState } from "react";

import { useAuth } from "../../app/auth";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardHeader } from "../../components/ui/Card";
import { Field, Select } from "../../components/ui/Form";
import { ConfirmDialog } from "../../components/ui/Modal";
import { EmptyState, ErrorState, Spinner } from "../../components/ui/States";
import { useToast } from "../../components/ui/Toast";
import type { DocumentKind, Rfq } from "../../demo/types";
import { type RfqDocument, documentApi } from "../../lib/backend";
import { cn, formatBytes, formatDateTime } from "../../lib/format";
import { useAppMutation } from "../../lib/mutation";

const MAX_MB = 50; // server limit (MAX_UPLOAD_MB); the server re-checks size and content

export const DOCUMENT_KINDS: { value: DocumentKind; label: string }[] = [
  { value: "drawing_pdf", label: "Drawing (PDF)" },
  { value: "drawing_image", label: "Drawing (image)" },
  { value: "step_model", label: "3D model (STEP)" },
  { value: "dxf", label: "2D CAD (DXF)" },
  { value: "customer_standard", label: "Customer standard" },
  { value: "supporting", label: "Supporting document" },
];

/** Quick client-side hint only; the server identifies files by their content and has the final say. */
const ALLOWED_EXT: Record<DocumentKind, string[]> = {
  drawing_pdf: ["pdf"],
  drawing_image: ["png", "jpg", "jpeg", "tif", "tiff"],
  step_model: ["step", "stp"],
  dxf: ["dxf"],
  customer_standard: ["pdf", "docx", "xlsx"],
  supporting: ["pdf", "docx", "xlsx", "png", "jpg", "jpeg"],
};

function guessKind(name: string): DocumentKind {
  const ext = name.split(".").pop()?.toLowerCase() ?? "";
  if (ext === "pdf") return "drawing_pdf";
  if (["step", "stp"].includes(ext)) return "step_model";
  if (ext === "dxf") return "dxf";
  if (["png", "jpg", "jpeg", "tif", "tiff"].includes(ext)) return "drawing_image";
  return "supporting";
}

export function DocumentsTab({ rfq }: { rfq: Rfq }) {
  const { can } = useAuth();
  const toast = useToast();
  const docs = useQuery({ queryKey: ["documents", rfq.id], queryFn: () => documentApi.list(rfq.id) });
  const inputRef = useRef<HTMLInputElement>(null);
  const [kind, setKind] = useState<DocumentKind | "auto">("auto");
  const [dragging, setDragging] = useState(false);
  const [toDelete, setToDelete] = useState<RfqDocument | null>(null);
  const [downloading, setDownloading] = useState<string | null>(null);
  const closed = ["won", "lost", "cancelled"].includes(rfq.status);

  const upload = useAppMutation(({ file, chosen }: { file: File; chosen: DocumentKind }) => documentApi.upload(rfq.id, chosen, file), {
    success: (d) => `${d.filename} uploaded${d.revision > 1 ? ` as revision ${d.revision}` : ""}`,
  });
  const remove = useAppMutation(documentApi.remove, { success: "Document removed", onSuccess: () => setToDelete(null) });

  function handleFiles(files: FileList | null) {
    if (!files) return;
    for (const file of Array.from(files)) {
      const chosen = kind === "auto" ? guessKind(file.name) : kind;
      const ext = file.name.split(".").pop()?.toLowerCase() ?? "";
      if (!ALLOWED_EXT[chosen].includes(ext)) {
        toast(`${file.name}: .${ext} is not accepted for ${DOCUMENT_KINDS.find((k) => k.value === chosen)?.label}`, "error");
        continue;
      }
      if (file.size > MAX_MB * 1024 * 1024) {
        toast(`${file.name} is larger than ${MAX_MB} MB`, "error");
        continue;
      }
      upload.mutate({ file, chosen });
    }
  }

  async function download(doc: RfqDocument) {
    setDownloading(doc.id);
    try {
      await documentApi.download(doc);
    } catch (e) {
      toast(e instanceof Error ? e.message : "Download failed", "error");
    } finally {
      setDownloading(null);
    }
  }

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDragging(false);
    handleFiles(e.dataTransfer.files);
  };

  return (
    <div className="space-y-6">
      {can("rfq:write") && !closed && (
        <Card className="p-4 sm:p-5">
          <div className="mb-4 max-w-xs">
            <Field label="Document type">
              <Select value={kind} onChange={(e) => setKind(e.target.value as DocumentKind | "auto")} options={[{ value: "auto", label: "Detect from file extension" }, ...DOCUMENT_KINDS]} />
            </Field>
          </div>
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
            className={cn("flex flex-col items-center justify-center rounded-lg border-2 border-dashed px-4 py-8 text-center transition-colors", dragging ? "border-navy-500 bg-navy-50" : "border-slate-300")}
          >
            <Upload className="mb-2 h-6 w-6 text-slate-400" aria-hidden />
            <p className="text-sm text-slate-700">Drag files here, or</p>
            <Button className="mt-2" variant="secondary" size="sm" onClick={() => inputRef.current?.click()} loading={upload.isPending}>
              Choose files
            </Button>
            <input
              ref={inputRef}
              type="file"
              multiple
              className="sr-only"
              aria-label="Upload documents"
              accept=".pdf,.png,.jpg,.jpeg,.tif,.tiff,.step,.stp,.dxf,.docx,.xlsx"
              onChange={(e: ChangeEvent<HTMLInputElement>) => {
                handleFiles(e.target.files);
                e.target.value = "";
              }}
            />
            <p className="mt-3 text-xs text-slate-500">PDF, PNG/JPG/TIFF, STEP, DXF, DOCX, XLSX · up to {MAX_MB} MB each · encrypted at rest</p>
          </div>
        </Card>
      )}

      <Card>
        <CardHeader title="Documents" description="Uploading a file with the same name adds a new revision; earlier revisions are kept." />
        {docs.isPending ? (
          <Spinner />
        ) : docs.error ? (
          <div className="p-4"><ErrorState error={docs.error} onRetry={() => void docs.refetch()} /></div>
        ) : docs.data.length === 0 ? (
          <EmptyState title="No documents yet" description="Upload the customer drawing and any standards or specifications." icon={<FileText className="h-5 w-5" />} />
        ) : (
          <ul className="divide-y divide-slate-100">
            {docs.data.map((d) => (
              <li key={d.id} className="flex items-center gap-3 px-4 py-3 sm:px-5">
                <FileText className="h-5 w-5 shrink-0 text-navy-400" aria-hidden />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium text-slate-900">{d.filename}</p>
                  <p className="truncate text-xs text-slate-500" title={`SHA-256 ${d.sha256}`}>
                    {formatBytes(d.size_bytes)} · {d.detected_type.toUpperCase()} · {d.uploaded_by_name ?? "—"} · {formatDateTime(d.uploaded_at)}
                  </p>
                </div>
                <div className="hidden items-center gap-2 sm:flex">
                  <Badge tone="navy">{DOCUMENT_KINDS.find((k) => k.value === d.kind)?.label}</Badge>
                  <Badge>Rev {d.revision}</Badge>
                </div>
                <button type="button" onClick={() => void download(d)} disabled={downloading === d.id} className="rounded p-1.5 text-slate-500 hover:bg-slate-100 disabled:opacity-50" aria-label={`Download ${d.filename}`}>
                  <Download className="h-4 w-4" />
                </button>
                {can("org:manage") && (
                  <button type="button" onClick={() => setToDelete(d)} className="rounded p-1.5 text-slate-400 hover:bg-red-50 hover:text-red-600" aria-label={`Remove ${d.filename}`}>
                    <Trash2 className="h-4 w-4" />
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
      </Card>
      <ConfirmDialog
        open={Boolean(toDelete)}
        onClose={() => setToDelete(null)}
        onConfirm={() => toDelete && remove.mutate(toDelete.id)}
        title="Remove document?"
        message={`${toDelete?.filename} (rev ${toDelete?.revision}) will be removed from this RFQ. It is kept in secure storage for traceability and the removal is recorded in the audit log.`}
        confirmLabel="Remove"
        danger
        loading={remove.isPending}
      />
    </div>
  );
}
