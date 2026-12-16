import { useEffect, useState } from "react";
import { AppShell, type PageId } from "./components/AppShell";
import { DashboardPage } from "./pages/DashboardPage";
import { CertiTracePage } from "./pages/CertiTracePage";
import { BulkVerifyPage } from "./pages/BulkVerifyPage";
import { StandardChangePage } from "./pages/StandardChangePage";
import { CompliancePage } from "./pages/CompliancePage";
import { TrustLedgerPage } from "./pages/TrustLedgerPage";

const pageIds: PageId[] = ["overview", "certitrace", "bulk-verify", "standard-change", "compliance", "trust-ledger"];

function readPage(): PageId {
  const candidate = window.location.hash.replace(/^#\/?/, "") as PageId;
  return pageIds.includes(candidate) ? candidate : "overview";
}

export default function App() {
  const [page, setPage] = useState<PageId>(readPage);

  useEffect(() => {
    const syncPage = () => setPage(readPage());
    window.addEventListener("hashchange", syncPage);
    return () => window.removeEventListener("hashchange", syncPage);
  }, []);

  const navigate = (nextPage: PageId) => {
    setPage(nextPage);
    window.location.hash = nextPage;
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  let content;
  switch (page) {
    case "certitrace": content = <CertiTracePage />; break;
    case "bulk-verify": content = <BulkVerifyPage />; break;
    case "standard-change": content = <StandardChangePage />; break;
    case "compliance": content = <CompliancePage />; break;
    case "trust-ledger": content = <TrustLedgerPage />; break;
    default: content = <DashboardPage onNavigate={navigate} />;
  }

  return <AppShell page={page} onNavigate={navigate}><div key={page} className="page-enter">{content}</div></AppShell>;
}
