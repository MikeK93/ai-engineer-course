export const brokerKeys = {
  root: ['broker'] as const,
  listings: () => [...brokerKeys.root, 'listings'] as const,
  listing: (id: string) => [...brokerKeys.root, 'listing', id] as const,
  sent: (id: string) => [...brokerKeys.root, 'sent', id] as const,
  jobs: () => [...brokerKeys.root, 'jobs'] as const,
  sources: () => [...brokerKeys.root, 'sources'] as const,
  engagement: () => [...brokerKeys.root, 'engagement'] as const,
  guardrails: () => [...brokerKeys.root, 'guardrails'] as const,
}