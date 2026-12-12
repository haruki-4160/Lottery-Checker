import { useState, useEffect, useCallback } from 'react';
import type { DrawDetail, LotteryTypeInfo } from './types';
import {
  fetchDrawsWithMeta,
  fetchLotteries,
  fetchLatestDraw,
  syncResultsAPI,
} from './api';
import { Navbar } from './components/Navbar';
import { TicketChecker } from './components/TicketChecker';
import { ResultsExplorer } from './components/ResultsExplorer';
import { ScheduleViewer } from './components/ScheduleViewer';
import { ClaimGuide } from './components/ClaimGuide';
import { ShieldCheck, Info, RefreshCw, AlertTriangle, WifiOff } from 'lucide-react';

export function App() {
  const [activeTab, setActiveTab] = useState<'checker' | 'results' | 'schedule' | 'guide'>('checker');
  const [lang, setLang] = useState<'en' | 'ml'>('en');
  const [draws, setDraws] = useState<DrawDetail[]>([]);
  const [lotteries, setLotteries] = useState<LotteryTypeInfo[]>([]);
  const [latestDraw, setLatestDraw] = useState<DrawDetail | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isOfflineData, setIsOfflineData] = useState(false);
  const [isSyncing, setIsSyncing] = useState(false);
  const [syncNotice, setSyncNotice] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  const loadInitialData = useCallback(async () => {
    try {
      const [drawsMeta, lList, lDraw] = await Promise.all([
        fetchDrawsWithMeta(),
        fetchLotteries(),
        fetchLatestDraw(),
      ]);
      setDraws(drawsMeta.data);
      setIsOfflineData(!drawsMeta.fromBackend);
      setLotteries(lList);
      setLatestDraw(lDraw || drawsMeta.data[0] || null);
    } catch (err) {
      console.error('Error loading initial data:', err);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    loadInitialData();
  }, [loadInitialData]);

  const handleSyncLatest = async () => {
    setIsSyncing(true);
    setSyncNotice(null);
    try {
      const res = await syncResultsAPI();
      await loadInitialData();
      if (res.new_draws_added > 0) {
        setSyncNotice({
          type: 'success',
          text:
            lang === 'en'
              ? `Synced ${res.new_draws_added} new draw(s): ${res.updated_draw_ids.join(', ')}`
              : `${res.new_draws_added} പുതിയ നറുക്കെടുപ്പ് ഫലങ്ങൾ ചേർത്തു.`,
        });
      } else if (res.errors && res.errors.length > 0) {
        setSyncNotice({
          type: 'error',
          text: `${res.latest_portal_draw ? `Portal latest: ${res.latest_portal_draw}. ` : ''}${res.errors[0]}`,
        });
      } else {
        setSyncNotice({
          type: 'success',
          text:
            lang === 'en'
              ? `Up to date (${res.latest_portal_draw || 'latest draws loaded'}).`
              : 'ഏറ്റവും പുതിയ ഫലങ്ങൾ നിലവിലുണ്ട്.',
        });
      }
    } catch (err: any) {
      setSyncNotice({
        type: 'error',
        text: err.message || 'Unable to sync latest results.',
      });
    } finally {
      setIsSyncing(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#0e1015] text-slate-100 flex flex-col font-sans">
      {/* Top Navigation */}
      <Navbar
        activeTab={activeTab}
        setActiveTab={setActiveTab}
        lang={lang}
        setLang={setLang}
      />

      {/* Main Container */}
      <main className="flex-1 max-w-5xl w-full mx-auto px-4 sm:px-6 py-6 sm:py-8 space-y-5">
        {!isLoading && (
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 px-4 py-3 rounded-xl bg-[#14171e] border border-orange-500/25 text-xs">
            <div className="flex items-center gap-2 text-slate-300">
              {isOfflineData ? (
                <>
                  <WifiOff className="w-4 h-4 text-amber-400 shrink-0" />
                  <span>
                    {lang === 'en'
                      ? 'Offline / Static Snapshot Mode — start the local backend to sync live draws.'
                      : 'ഓഫ്‌ലൈൻ മോഡ് — പുതിയ ഫലങ്ങൾക്കായി ബാക്ക്എൻഡ് സെർവർ പ്രവർത്തിപ്പിക്കുക.'}
                  </span>
                </>
              ) : (
                <>
                  <span className="w-2 h-2 rounded-full bg-emerald-400 shrink-0" />
                  <span>
                    {lang === 'en'
                      ? `Live Backend Connected (${draws.length} draws loaded, latest: ${latestDraw?.draw_date || 'N/A'})`
                      : `ലൈവ് സെർവർ ബന്ധിപ്പിച്ചു (${draws.length} ഫലങ്ങൾ)`}
                  </span>
                </>
              )}
            </div>

            <button
              onClick={handleSyncLatest}
              disabled={isSyncing || isOfflineData}
              className="inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#1e222c] hover:bg-[#262c38] disabled:opacity-50 border border-orange-500/40 text-orange-400 font-bold transition-colors cursor-pointer self-start sm:self-center"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${isSyncing ? 'animate-spin' : ''}`} />
              <span>
                {isSyncing
                  ? (lang === 'en' ? 'Syncing...' : 'സിങ്ക് ചെയ്യുന്നു...')
                  : (lang === 'en' ? 'Sync Latest Results' : 'പുതിയ ഫലങ്ങൾ എടുക്കുക')}
              </span>
            </button>
          </div>
        )}

        {syncNotice && (
          <div
            className={`px-4 py-3 rounded-xl border text-xs font-semibold flex items-start gap-2 ${
              syncNotice.type === 'error'
                ? 'bg-amber-950/60 border-amber-500/40 text-amber-200'
                : 'bg-emerald-950/60 border-emerald-500/40 text-emerald-200'
            }`}
          >
            <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
            <span>{syncNotice.text}</span>
          </div>
        )}

        {isLoading ? (
          <div className="flex flex-col items-center justify-center py-24 gap-4">
            <div className="w-10 h-10 border-4 border-orange-500 border-t-transparent rounded-full animate-spin"></div>
            <p className="text-xs text-orange-400 font-bold uppercase tracking-wider">
              {lang === 'en' ? 'Loading Kerala Lottery Data...' : 'വിവരങ്ങൾ ലഭ്യമാക്കുന്നു...'}
            </p>
          </div>
        ) : (
          <div>
            {activeTab === 'checker' && (
              <TicketChecker
                draws={draws}
                latestDraw={latestDraw}
                lang={lang}
              />
            )}

            {activeTab === 'results' && (
              <ResultsExplorer
                draws={draws}
                lang={lang}
              />
            )}

            {activeTab === 'schedule' && (
              <ScheduleViewer
                lotteries={lotteries}
                lang={lang}
              />
            )}

            {activeTab === 'guide' && (
              <ClaimGuide
                lang={lang}
              />
            )}
          </div>
        )}
      </main>

      {/* Footer */}
      <footer className="border-t-2 border-orange-500/20 bg-[#12141a] mt-12 py-8 shadow-[0_-4px_20px_rgba(0,0,0,0.5)]">
        <div className="max-w-5xl mx-auto px-4 sm:px-6 text-center space-y-3 text-xs text-slate-400">
          <div className="flex items-center justify-center gap-2 text-orange-400 font-bold">
            <ShieldCheck className="w-4 h-4" />
            <span>
              {lang === 'en'
                ? 'Official Results should be verified with the Kerala State Government Gazette'
                : 'ഫലങ്ങൾ കേരള ഗസറ്റുമായി ഒത്തുനോക്കി ഉറപ്പുവരുത്തുക'}
            </span>
          </div>

          <p className="max-w-2xl mx-auto leading-relaxed text-slate-400 text-[11px] font-medium">
            {lang === 'en'
              ? 'BhagyaCheck is an independent result verification utility designed for lottery ticket buyers in Kerala. This application is not an official sales agency or direct subsidiary of the Directorate of Kerala State Lotteries.'
              : 'ലോട്ടറി ഫലങ്ങൾ വേഗത്തിൽ പരിശോധിക്കാൻ സഹായിക്കുന്ന സ്വതന്ത്ര പ്ലാറ്റ്ഫോമാണിത്. ഇത് ഔദ്യോഗിക വിൽപന കേന്ദ്രമല്ല.'}
          </p>

          <div className="pt-2 text-slate-500 flex items-center justify-center gap-4 text-[11px] font-medium">
            <span>&copy; {new Date().getFullYear()} BhagyaCheck Kerala</span>
            <span>&bull;</span>
            <span className="flex items-center gap-1 text-orange-400/90 font-bold">
              <Info className="w-3 h-3" />
              {lang === 'en' ? 'Live Camera OCR & Barcode Verified' : 'ക്യാമറ & OCR സാങ്കേതികവിദ്യ'}
            </span>
          </div>
        </div>
      </footer>
    </div>
  );
}

export default App;
