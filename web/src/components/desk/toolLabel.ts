export function toolLabel(tool: string): string {
  if (tool === 'request_more_details') return 'Request more details'
  if (tool === 'submit_offer') return 'Submit an offer'
  if (tool === 'search_corpus') return 'Search corpus'
  if (tool === 'calculate') return 'Calculate'
  if (tool === 'property_metrics') return 'Property metrics'
  return tool.replaceAll('_', ' ')
}
