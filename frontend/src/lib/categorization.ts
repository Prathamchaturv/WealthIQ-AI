import type { CategorizationSource, Relationship } from './finance'

const sourceLabels: Record<CategorizationSource, string> = {
  manual: 'You chose this',
  correction: 'Learned from your correction',
  person_tag: 'Tagged person',
  dictionary: 'Known merchant',
  keyword: 'Keyword',
  local_shop: 'Local shop words',
  person_rule: 'Looks like a person',
  model: 'Model estimate',
  llm: 'AI lookup (merchant name only)',
  fallback: 'No match',
  rule: 'Merchant rule',
  legacy: 'Older method',
  demo: 'Demo category',
}

export function categorizationLabel(source: CategorizationSource): string {
  return sourceLabels[source] ?? source
}

export function confidencePercent(confidence: string | null): number | null {
  return confidence ? Math.round(Number(confidence) * 100) : null
}

export const relationshipOptions: { value: Relationship; label: string; hint: string }[] = [
  { value: 'friend', label: 'Friend', hint: 'Friends & Family' },
  { value: 'family', label: 'Family', hint: 'Friends & Family' },
  { value: 'landlord', label: 'Landlord', hint: 'Housing' },
  { value: 'maid', label: 'Household help', hint: 'Housing' },
  { value: 'tutor', label: 'Tutor', hint: 'Education' },
  { value: 'other', label: 'Other', hint: 'Friends & Family' },
]
