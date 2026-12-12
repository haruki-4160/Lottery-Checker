import type {
  DrawDetail,
  LotteryTypeInfo,
  TicketCheckRequest,
  TicketCheckResponse,
  WinningTierMatch,
} from './types';
import { DEFAULT_DRAWS, DEFAULT_LOTTERY_TYPES } from './data/defaultDraws';

const API_BASE = '/api';

export interface SyncResultsResponse {
  status: string;
  new_draws_added: number;
  updated_draw_ids: string[];
  latest_portal_draw: string | null;
  errors: string[];
}

export interface FetchWithMeta<T> {
  data: T;
  fromBackend: boolean;
}

export async function fetchLotteries(): Promise<LotteryTypeInfo[]> {
  try {
    const res = await fetch(`${API_BASE}/lotteries`);
    if (!res.ok) throw new Error('Failed to fetch lottery types');
    const contentType = res.headers.get('content-type') || '';
    if (!contentType.includes('application/json')) {
      throw new Error('Non-JSON response from /api/lotteries');
    }
    return await res.json();
  } catch (err) {
    console.info('Using local data for lottery types:', err);
    return DEFAULT_LOTTERY_TYPES;
  }
}

export async function fetchDrawsWithMeta(): Promise<FetchWithMeta<DrawDetail[]>> {
  try {
    const res = await fetch(`${API_BASE}/draws`);
    if (!res.ok) throw new Error('Failed to fetch draws');
    const contentType = res.headers.get('content-type') || '';
    if (!contentType.includes('application/json')) {
      throw new Error('Non-JSON response from /api/draws');
    }
    return { data: await res.json(), fromBackend: true };
  } catch (err) {
    console.info('Using local data for draws:', err);
    return { data: DEFAULT_DRAWS, fromBackend: false };
  }
}

export async function fetchDraws(): Promise<DrawDetail[]> {
  const { data } = await fetchDrawsWithMeta();
  return data;
}

export async function fetchLatestDraw(): Promise<DrawDetail | null> {
  try {
    const res = await fetch(`${API_BASE}/draws/latest`);
    if (!res.ok) throw new Error('Failed to fetch latest draw');
    const contentType = res.headers.get('content-type') || '';
    if (!contentType.includes('application/json')) {
      throw new Error('Non-JSON response from /api/draws/latest');
    }
    return await res.json();
  } catch (err) {
    console.info('Using local data for latest draw:', err);
    return DEFAULT_DRAWS[0] || null;
  }
}

export async function syncResultsAPI(force = false): Promise<SyncResultsResponse> {
  const res = await fetch(`${API_BASE}/sync-results?force=${force ? 'true' : 'false'}`, {
    method: 'POST',
  });
  const contentType = res.headers.get('content-type') || '';
  if (!res.ok || !contentType.includes('application/json')) {
    throw new Error(
      'Backend sync service is unavailable. Run the local FastAPI server to fetch live Kerala lottery draws.'
    );
  }
  return await res.json();
}

/**
 * Client-side lottery verification fallback for static Vercel hosting.
 */
export function verifyTicketClient(
  draw: DrawDetail,
  rawSeries: string,
  rawNumber: string
): TicketCheckResponse {
  const normSeries = rawSeries.trim().toUpperCase();
  const normNum = rawNumber.replace(/[^0-9]/g, '');

  if (!/^[A-Z]{2}$/.test(normSeries)) {
    throw new Error('Series code must be exactly 2 letters (e.g. MG).');
  }
  if (!/^\d{6}$/.test(normNum)) {
    throw new Error('Ticket number must contain exactly 6 numeric digits.');
  }

  const matches: WinningTierMatch[] = [];
  let totalAmount = 0;
  let firstPrizeWon = false;

  let firstPrizeSeriesPrefix: string | null = null;
  if (draw.first_prize_winner) {
    const fpParts = draw.first_prize_winner.trim().split(/\s+/);
    if (fpParts.length === 2 && fpParts[0]) {
      firstPrizeSeriesPrefix = fpParts[0].toUpperCase()[0];
    }
  }

  const firstTier = draw.prizes.find((p) => p.tier_id === 1);
  if (firstTier) {
    for (const winCode of firstTier.numbers) {
      const parts = winCode.trim().split(/\s+/);
      if (parts.length === 2) {
        if (!firstPrizeSeriesPrefix && parts[0]) {
          firstPrizeSeriesPrefix = parts[0].toUpperCase()[0];
        }
        if (normSeries === parts[0].toUpperCase() && normNum === parts[1]) {
          firstPrizeWon = true;
          matches.push({
            tier_name: firstTier.tier_name,
            prize_amount: firstTier.amount,
            matched_pattern: winCode,
            match_reason: 'Exact match for Series and all 6 Digits',
          });
          totalAmount += firstTier.amount;
          break;
        }
      } else if (parts.length === 1 && normNum === parts[0]) {
        firstPrizeWon = true;
        matches.push({
          tier_name: firstTier.tier_name,
          prize_amount: firstTier.amount,
          matched_pattern: winCode,
          match_reason: 'Exact 6-digit match for 1st Prize',
        });
        totalAmount += firstTier.amount;
        break;
      }
    }
  }

  // Consolation prize
  const consolationTier = draw.prizes.find((p) => p.match_type === 'consolation');
  let consolationNum = draw.consolation_number;
  if (!consolationNum && draw.first_prize_winner) {
    const fpParts = draw.first_prize_winner.trim().split(/\s+/);
    if (fpParts.length === 2) consolationNum = fpParts[1];
  }

  if (!firstPrizeWon && consolationTier && consolationNum) {
    const explicitEntries = consolationTier.numbers
      .map((n) => n.trim())
      .filter((n) => n.includes(' '));

    if (explicitEntries.length > 0) {
      for (const entry of explicitEntries) {
        const [cSer, cNum] = entry.split(/\s+/, 2);
        if (normSeries === cSer.toUpperCase() && normNum === cNum) {
          matches.push({
            tier_name: consolationTier.tier_name,
            prize_amount: consolationTier.amount,
            matched_pattern: entry,
            match_reason: `Matched consolation ticket ${entry}`,
          });
          totalAmount += consolationTier.amount;
          break;
        }
      }
    } else if (
      normNum === consolationNum &&
      (firstPrizeSeriesPrefix === null || normSeries[0] === firstPrizeSeriesPrefix)
    ) {
      matches.push({
        tier_name: consolationTier.tier_name,
        prize_amount: consolationTier.amount,
        matched_pattern: normNum,
        match_reason: `Matched all 6 digits (${normNum}) of 1st Prize with participating series ${normSeries}`,
      });
      totalAmount += consolationTier.amount;
    }
  }

  // Remaining prize tiers
  for (const tier of draw.prizes) {
    if (tier.tier_id === 1 || tier.match_type === 'consolation') continue;

    for (const pattern of tier.numbers) {
      const pClean = pattern.trim();
      if (pClean.includes(' ')) {
        const [pSer, pNum] = pClean.split(/\s+/, 2);
        if (normSeries === pSer.toUpperCase() && normNum === pNum) {
          matches.push({
            tier_name: tier.tier_name,
            prize_amount: tier.amount,
            matched_pattern: pClean,
            match_reason: `Exact match for series and 6 digits in ${tier.tier_name}`,
          });
          totalAmount += tier.amount;
          break;
        }
      } else if (pClean.length === 6 && normNum === pClean) {
        matches.push({
          tier_name: tier.tier_name,
          prize_amount: tier.amount,
          matched_pattern: pClean,
          match_reason: `Matched all 6 digits in ${tier.tier_name}`,
        });
        totalAmount += tier.amount;
        break;
      } else if (
        (pClean.length === 4 || (tier.match_type === 'suffix' && (pClean.length === 2 || pClean.length === 3))) &&
        normNum.endsWith(pClean)
      ) {
        matches.push({
          tier_name: tier.tier_name,
          prize_amount: tier.amount,
          matched_pattern: pClean,
          match_reason: `Last ${pClean.length} digits (${pClean}) match in ${tier.tier_name}`,
        });
        totalAmount += tier.amount;
        break;
      }
    }
  }

  const isWinner = matches.length > 0;
  let claimInstructions = 'Not a winning ticket. Better luck in the next draw!';
  if (totalAmount > 100000) {
    claimInstructions =
      'Jackpot! For prizes exceeding ₹1,00,000, submit the original ticket with PAN Card, Aadhaar Card, Passport-size photos, and bank passbook directly to the Director of State Lotteries, Vikas Bhavan, Thiruvananthapuram within 30 days of the draw.';
  } else if (totalAmount > 5000) {
    claimInstructions =
      'Congratulations! Prizes between ₹5,001 and ₹1,00,000 can be claimed at any District Lottery Office (DLO) or Sub-Treasury in Kerala with valid photo ID and original ticket.';
  } else if (totalAmount > 0) {
    claimInstructions =
      'Congratulations! Prizes up to ₹5,000 can be claimed directly from any authorized Kerala lottery agency or ticket seller in Kerala.';
  }

  return {
    is_winner: isWinner,
    ticket_full: `${normSeries} ${normNum}`,
    draw_id: draw.draw_id,
    lottery_name: draw.lottery_name,
    draw_date: draw.draw_date,
    total_prize_amount: totalAmount,
    winning_tiers: matches,
    claim_instructions: claimInstructions,
    pdf_url: draw.pdf_url,
    source_url: draw.source_url,
    checked_at: new Date().toLocaleString(),
  };
}

export async function checkTicketAPI(req: TicketCheckRequest): Promise<TicketCheckResponse> {
  try {
    const res = await fetch(`${API_BASE}/check-ticket`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
    });
    const contentType = res.headers.get('content-type') || '';
    if (res.ok && contentType.includes('application/json')) {
      return await res.json();
    }
    if ((res.status === 400 || res.status === 422 || res.status === 404) && contentType.includes('application/json')) {
      const errBody = await res.json();
      throw new Error(errBody.detail || 'Invalid ticket check request.');
    }
  } catch (e: any) {
    // Re-throw explicit API validation / missing draw errors
    if (e instanceof Error && !e.message.includes('Failed to fetch')) {
      throw e;
    }
    console.info('Backend API unavailable, evaluating on client-side engine:', e);
  }

  // Fallback to client-side verification engine (static hosting)
  const targetDraw = req.draw_id
    ? DEFAULT_DRAWS.find((d) => d.draw_id.toUpperCase() === req.draw_id?.toUpperCase())
    : DEFAULT_DRAWS[0];

  if (!targetDraw) {
    throw new Error(`Draw '${req.draw_id}' not found in offline draw cache.`);
  }

  return verifyTicketClient(targetDraw, req.series, req.number);
}
