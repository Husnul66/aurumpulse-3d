import { Suspense } from "react";
import SnapshotView from "@/components/SnapshotView";

export function generateStaticParams() {
  return [{ id: "btc" }, { id: "gold" }, { id: "gold-down" }, { id: "forex" }];
}

export default async function SnapshotPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return (
    <Suspense
      fallback={
        <main className="snapshot-page">
          <div className="snapshot-card">Piyasa uyarısı yükleniyor…</div>
        </main>
      }
    >
      <SnapshotView id={id} />
    </Suspense>
  );
}
