export type DcfInputs = {
  cashFlow: number;
  growth: number;
  terminalGrowth: number;
  discount: number;
  cash?: number;
  debt?: number;
  shares?: number;
  equityCashFlow?: boolean;
};

export function calculateScenario(input: DcfInputs) {
  const { cashFlow, growth, terminalGrowth, discount, cash, debt, shares } = input;
  if ([cashFlow, growth, terminalGrowth, discount, cash ?? 0, debt ?? 0, shares ?? 1].some((n) => !Number.isFinite(n))) {
    throw new Error("Enter finite numbers for your assumptions.");
  }
  if (cashFlow <= 0) throw new Error("This constant-growth model needs a positive annual cash-flow base.");
  if (growth <= -100 || growth > 100 || terminalGrowth <= -100 || terminalGrowth > 25 || discount <= 0 || discount > 100 || discount <= terminalGrowth) {
    throw new Error("Use growth above −100% and at most 100%, terminal growth above −100% and at most 25%, and a discount rate above terminal growth between 0% and 100%.");
  }
  if ((cash ?? 0) < 0 || (debt ?? 0) < 0 || (shares ?? 1) <= 0) {
    throw new Error("Cash and debt must be nonnegative, and the share count must be positive.");
  }
  const cashFlows = Array.from({ length: 5 }, (_, index) => cashFlow * (1 + growth / 100) ** (index + 1));
  const valueAt = (rate: number, terminal: number) => {
    if (rate <= 0 || rate <= terminal || terminal <= -100) return null;
    const power = 1 + rate / 100;
    const terminalValue = cashFlows[4] * (1 + terminal / 100) / ((rate - terminal) / 100);
    const presentValue = cashFlows.reduce((total, flow, index) => total + flow / power ** (index + 1), 0) + terminalValue / power ** 5;
    const equity = input.equityCashFlow ? presentValue : cash !== undefined && debt !== undefined ? presentValue + cash - debt : null;
    const perShare = equity !== null && shares !== undefined ? equity / shares : null;
    return [presentValue, equity ?? 0, perShare ?? 0].every(Number.isFinite) ? { presentValue, equity, perShare } : null;
  };
  const base = valueAt(discount, terminalGrowth);
  if (!base) throw new Error("The entered assumptions produce a value outside the calculator’s range.");
  const sensitivity = [-1, 0, 1].map((shift) => ({
    rate: discount + shift,
    cells: [-1, 0, 1].map((change) => valueAt(discount + shift, terminalGrowth + change)),
  }));
  return { ...base, cashFlows, sensitivity };
}

export type PricePoint = { date: string; price: number };
function dailyReturns(points: PricePoint[]) {
  return points.slice(1).map((point, index) => ({
    from: points[index].date, to: point.date, value: point.price / points[index].price - 1,
  }));
}

const average = (values: number[]) => values.reduce((total, value) => total + value, 0) / values.length;

export function calculateRisk(stock: PricePoint[], benchmark?: PricePoint[]) {
  const returns = dailyReturns(stock);
  if (returns.length < 2) throw new Error("At least two daily returns are required.");
  const mean = average(returns.map((row) => row.value));
  const variance = returns.reduce((total, row) => total + (row.value - mean) ** 2, 0) / (returns.length - 1);
  let peak = stock[0].price;
  let drawdown = 0;
  const start = stock[0].date;
  const end = stock.at(-1)!.date;
  const path = stock.map((point) => {
    peak = Math.max(peak, point.price);
    drawdown = Math.max(drawdown, 1 - point.price / peak);
    return { date: point.date, primary: point.price / stock[0].price * 100 };
  });
  let beta: number | null = null;
  let paired = 0;
  if (benchmark) {
    const lookup = new Map(dailyReturns(benchmark).map((row) => [`${row.from}/${row.to}`, row.value]));
    const pairs = returns.flatMap((row) => {
      const benchmarkReturn = lookup.get(`${row.from}/${row.to}`);
      return benchmarkReturn === undefined ? [] : [[row.value, benchmarkReturn] as const];
    });
    paired = pairs.length;
    if (paired >= 20) {
      const stockMean = average(pairs.map(([value]) => value));
      const benchmarkMean = average(pairs.map(([, value]) => value));
      const benchmarkVariance = pairs.reduce((total, [, value]) => total + (value - benchmarkMean) ** 2, 0);
      const covariance = pairs.reduce((total, [stockValue, value]) => total + (stockValue - stockMean) * (value - benchmarkMean), 0);
      beta = benchmarkVariance === 0 ? null : covariance / benchmarkVariance;
    }
  }
  return { start, end, returns: returns.length, periodReturn: (stock.at(-1)!.price / stock[0].price - 1) * 100,
    volatility: returns.length >= 20 ? Math.sqrt(variance * 252) * 100 : null, drawdown: drawdown * 100, path, beta, paired };
}
