import { execFileSync, spawn } from "node:child_process";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { join, resolve } from "node:path";
import { createInterface } from "node:readline";
import { splitAdjustedPrices } from "../lib/us-market.ts";

const [database, destination] = process.argv.slice(2);
if (!database || !destination) throw new Error("Usage: build-us-market.mjs DOLT_DATABASE OUTPUT_DIRECTORY");

const entries = JSON.parse(await readFile(new URL("../data/sec-listed-companies.json", import.meta.url), "utf8"));
const symbols = new Set(entries.map(([, , ticker]) => ticker.replace("-", ".")));
symbols.add("SPY");

const asOf = new Date();
const end = asOf.toISOString().slice(0, 10);
asOf.setUTCDate(asOf.getUTCDate() - 365);
const since = asOf.toISOString().slice(0, 10);
const revision = execFileSync("dolt", ["log", "-n", "1", "--oneline"], { cwd: resolve(database), encoding: "utf8" }).trim().split(/\s+/, 1)[0];
const rowsByTicker = new Map();

async function readSql(query, onRow) {
  const child = spawn("dolt", ["sql", "-r", "csv", "-q", query], { cwd: resolve(database), stdio: ["ignore", "pipe", "inherit"] });
  const finished = new Promise((resolve, reject) => {
    child.once("error", reject);
    child.once("close", code => code === 0 ? resolve() : reject(new Error(`Dolt SQL exited with ${code}`)));
  });
  let header = true;
  for await (const line of createInterface({ input: child.stdout, crlfDelay: Infinity })) {
    if (header) { header = false; continue; }
    const [ticker, date, ...values] = line.split(",");
    if (symbols.has(ticker)) onRow(ticker, date, values);
  }
  await finished;
}

function append(ticker, row) {
  if (!rowsByTicker.has(ticker)) rowsByTicker.set(ticker, []);
  rowsByTicker.get(ticker).push({ act_symbol: ticker, ...row });
}

await readSql(`SELECT act_symbol,date,close FROM ohlcv WHERE date BETWEEN '${since}' AND '${end}'`, (ticker, date, [close]) => {
  append(ticker, { date, close, to_factor: null, for_factor: null });
});
await readSql(`SELECT act_symbol,ex_date,to_factor,for_factor FROM split WHERE ex_date BETWEEN '${since}' AND '${end}'`, (ticker, date, [to, from]) => {
  append(ticker, { date, close: null, to_factor: to, for_factor: from });
});

const points = new Map();
for (const [ticker, rows] of rowsByTicker) {
  try {
    points.set(ticker, splitAdjustedPrices(rows, ticker));
  } catch (error) {
    console.warn(`Skipping ${ticker} due to invalid source data: ${error.message}`);
  }
}
const dates = [...new Set([...points.values()].flatMap(series => series.map(point => point.date)))].sort();
const latest = points.get("SPY")?.at(-1)?.date;
if (!latest || points.get("SPY").length < 200 || (points.get("AAPL")?.length ?? 0) < 200 || points.size < 1_000) {
  throw new Error("The published snapshot needs broad coverage and a full SPY and AAPL history");
}
if (Date.parse(end) - Date.parse(latest) > 10 * 86_400_000) throw new Error(`Price source is stale as of ${latest}`);

const positions = new Map(dates.map((date, index) => [date, index]));
await mkdir(destination, { recursive: true });
const shards = new Map();
for (const [ticker, series] of points) {
  if (!/^[A-Z0-9][A-Z0-9.]{0,14}$/.test(ticker) || !series.length) continue;
  const prefix = ticker[0];
  if (!shards.has(prefix)) shards.set(prefix, Object.create(null));
  const prices = Array(dates.length).fill(null);
  for (const point of series) prices[positions.get(point.date)] = Number(point.price.toPrecision(9));
  shards.get(prefix)[ticker] = prices;
}
for (const [prefix, series] of shards) {
  await writeFile(join(destination, `market-${prefix}.json`), JSON.stringify({
    source: "https://www.dolthub.com/repositories/post-no-preference/stocks",
    license: "https://creativecommons.org/licenses/by-sa/4.0/",
    revision, dates, series,
  }));
}
console.log(`Prepared ${shards.size} market files for ${points.size} symbols, through ${latest} (Dolt ${revision}).`);
