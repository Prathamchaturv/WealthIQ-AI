const currencyFormatters = new Map<string, Intl.NumberFormat>()

function getCurrencyFormatter(currency: string): Intl.NumberFormat {
  const cached = currencyFormatters.get(currency)
  if (cached) return cached
  const formatter = new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency,
    maximumFractionDigits: 2,
  })
  currencyFormatters.set(currency, formatter)
  return formatter
}

export function formatCurrency(amount: number, currency = 'INR'): string {
  return getCurrencyFormatter(currency).format(amount)
}

const compactFormatters = new Map<string, Intl.NumberFormat>()

// Compact amounts such as 1.5L or 12K, with the currency symbol supplied by Intl
// for whichever currency the account uses.
export function formatCompactCurrency(amount: number, currency = 'INR'): string {
  let formatter = compactFormatters.get(currency)
  if (!formatter) {
    formatter = new Intl.NumberFormat('en-IN', {
      style: 'currency',
      currency,
      notation: 'compact',
      minimumFractionDigits: 0,
      maximumFractionDigits: 1,
    })
    compactFormatters.set(currency, formatter)
  }
  return formatter.format(amount)
}

export function getProgressPercent(saved: number, target: number): number {
  if (target <= 0) return 0
  return Math.min(100, Math.round((saved / target) * 100))
}
