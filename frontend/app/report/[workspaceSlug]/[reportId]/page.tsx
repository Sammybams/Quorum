import PrintReportClient from "./print-report-client";

export default async function ReportPrintPage(
  props: {
    params: Promise<{ workspaceSlug: string; reportId: string }>;
  }
) {
  const params = await props.params;
  return <PrintReportClient params={params} />;
}
