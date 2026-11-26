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

export function formatCompactCurrency(amount: number, currency = 'INR'): string {
  if (currency !== 'INR') {
    if (amount >= 100000) return `${currency} ${(amount / 100000).toFixed(1)}L`
    if (amount >= 1000) return `${currency} ${(amount / 1000).toFixed(0)}k`
    return formatCurrency(amount, currency)
  }
  if (amount >= 100000) {
    const lakhs = amount / 100000
    return `₹${Number.isInteger(lakhs) ? lakhs : lakhs.toFixed(1)}L`
  }
  if (amount >= 1000) {
    return `₹${(amount / 1000).toFixed(0)}k`
  }
  return formatCurrency(amount)
}

export function getProgressPercent(saved: number, target: number): number {
  if (target <= 0) return 0
  return Math.min(100, Math.round((saved / target) * 100))
}
