import { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowRight,
  MessageCircle,
  Mic,
  MicOff,
  RotateCcw,
  Send,
  Sparkles,
  Square,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import { mayaChat } from "../api";
import { getMayaVoicePrefs, setMayaVoicePrefs } from "../utils/webauthn";

const FEMALE_VOICE_HINTS = [
  "samantha",
  "veena",
  "karen",
  "tessa",
  "moira",
  "aria",
  "zira",
  "victoria",
  "kate",
  "serena",
  "female",
  "google uk english female",
  "google us english",
  "ava",
  "allison",
  "susan",
];

const MALE_VOICE_HINTS = [
  "rishi",
  "daniel",
  "oliver",
  "aaron",
  "alex",
  "fred",
  "david",
  "guy",
  "arthur",
  "male",
  "google uk english male",
  "mark",
  "ryan",
];

function selectVoiceForGender(voices, gender) {
  if (!voices || voices.length === 0) {
    return { voice: null, label: "System default", usePitchFallback: true };
  }

  const enVoices = voices.filter((v) => (v.lang || "").toLowerCase().startsWith("en"));
  const pool = enVoices.length > 0 ? enVoices : voices;

  const localeScore = (lang) => {
    const l = (lang || "").toLowerCase();
    if (l.startsWith("en-in")) return 3;
    if (l.startsWith("en-gb")) return 2;
    if (l.startsWith("en-us")) return 1;
    return 0;
  };

  const hints = gender === "male" ? MALE_VOICE_HINTS : FEMALE_VOICE_HINTS;
  const oppHints = gender === "male" ? FEMALE_VOICE_HINTS : MALE_VOICE_HINTS;

  const matched = pool
    .filter((v) => {
      const n = (v.name || "").toLowerCase();
      return hints.some((h) => n.includes(h)) && !oppHints.some((o) => n.includes(o) && !n.includes(gender));
    })
    .sort((a, b) => localeScore(b.lang) - localeScore(a.lang));

  if (matched.length > 0) {
    const chosen = matched[0];
    return {
      voice: chosen,
      label: `${chosen.name} (${chosen.lang})`,
      usePitchFallback: false,
    };
  }

  const sortedPool = [...pool].sort((a, b) => localeScore(b.lang) - localeScore(a.lang));
  const nonOpposite = sortedPool.find(
    (v) => !oppHints.some((o) => (v.name || "").toLowerCase().includes(o))
  );
  const chosen = nonOpposite || sortedPool[0];
  return {
    voice: chosen,
    label: chosen ? `${chosen.name} (pitch adjusted)` : "System default (pitch adjusted)",
    usePitchFallback: true,
  };
}

export default function MayaWidget({
  activePage,
  planData,
  onNavigate,
  onReplayTour,
}) {
  const initialPrefs = getMayaVoicePrefs();
  const [open, setOpen] = useState(false);
  const [voiceGender, setVoiceGender] = useState(initialPrefs.gender);
  const [autoSpeak, setAutoSpeak] = useState(initialPrefs.autoSpeak);
  const [voices, setVoices] = useState([]);
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState([
    {
      id: "maya_intro",
      role: "maya",
      text: "Hi, I'm Maya. Ask about your plan, simulated CPM fees, trends, or validation metrics.",
      suggested_page: null,
      suggested_label: null,
    },
  ]);
  const [isSending, setIsSending] = useState(false);
  const [speakingMsgId, setSpeakingMsgId] = useState(null);
  const [isListening, setIsListening] = useState(false);
  const [interimText, setInterimText] = useState("");
  const [micNote, setMicNote] = useState("");

  const recognitionRef = useRef(null);
  const messagesEndRef = useRef(null);

  useEffect(() => {
    if (typeof window === "undefined" || !("speechSynthesis" in window)) return undefined;
    const loadVoices = () => {
      const list = window.speechSynthesis.getVoices();
      if (list && list.length > 0) setVoices(list);
    };
    loadVoices();
    window.speechSynthesis.onvoiceschanged = loadVoices;
    return () => {
      if (window.speechSynthesis.onvoiceschanged === loadVoices) {
        window.speechSynthesis.onvoiceschanged = null;
      }
    };
  }, []);

  const resolvedVoice = useMemo(
    () => selectVoiceForGender(voices, voiceGender),
    [voices, voiceGender]
  );

  const stopSpeech = () => {
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    setSpeakingMsgId(null);
  };

  const speakText = (msgId, text) => {
    if (typeof window === "undefined" || !("speechSynthesis" in window) || !text) return;
    stopSpeech();
    const utter = new SpeechSynthesisUtterance(text);
    if (resolvedVoice.voice) {
      utter.voice = resolvedVoice.voice;
    }
    utter.lang = resolvedVoice.voice?.lang || "en-IN";
    utter.pitch = resolvedVoice.usePitchFallback ? (voiceGender === "male" ? 0.9 : 1.08) : 1.0;
    utter.rate = 1.0;
    utter.onend = () => setSpeakingMsgId((cur) => (cur === msgId ? null : cur));
    utter.onerror = () => setSpeakingMsgId((cur) => (cur === msgId ? null : cur));
    setSpeakingMsgId(msgId);
    window.speechSynthesis.speak(utter);
  };

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, open]);

  useEffect(() => {
    if (!open) {
      stopSpeech();
      if (recognitionRef.current && isListening) {
        try {
          recognitionRef.current.stop();
        } catch {
          // ignore
        }
        setIsListening(false);
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const sendMessage = async (rawText, fromVoice = false) => {
    const text = (rawText || "").trim();
    if (!text || isSending) return;
    setMicNote("");
    stopSpeech();

    const userMsg = {
      id: `u_${Date.now()}`,
      role: "user",
      text,
    };
    const nextHistory = [...messages, userMsg];
    setMessages(nextHistory);
    setInput("");
    setIsSending(true);

    const planSummary = planData?.plan
      ? {
          product: planData.parsed_goal?.product,
          budget_inr: planData.plan.budget_inr,
          total_allocated_inr: planData.plan.total_allocated_inr,
          utilization_pct: planData.plan.utilization_pct,
          total_pred_views_median: planData.plan.total_pred_views_median,
          total_pred_eng_median: planData.plan.total_pred_eng_median,
          creator_count: planData.plan.selected_creators?.length || 0,
          selected_creators: (planData.plan.selected_creators || []).map((c) => c.creator_id),
          top_runner_up_id: planData.plan.top_runner_up_id,
        }
      : null;

    try {
      const res = await mayaChat({
        message: text,
        history: nextHistory.slice(-6).map((m) => ({ role: m.role, content: m.text })),
        active_page: activePage,
        plan_summary: planSummary,
      });

      const replyMsg = {
        id: `m_${Date.now()}`,
        role: "maya",
        text: res.reply,
        suggested_page: res.suggested_page || null,
        suggested_label: res.suggested_label || null,
      };
      setMessages((prev) => [...prev, replyMsg]);
      if (fromVoice || autoSpeak) {
        speakText(replyMsg.id, res.reply);
      }
    } catch (err) {
      const errMsg = {
        id: `m_err_${Date.now()}`,
        role: "maya",
        text: err?.message || "Maya could not reach the server right now. Please try again.",
        suggested_page: null,
        suggested_label: null,
      };
      setMessages((prev) => [...prev, errMsg]);
    } finally {
      setIsSending(false);
    }
  };

  const toggleMic = () => {
    setMicNote("");
    if (isListening && recognitionRef.current) {
      try {
        recognitionRef.current.stop();
      } catch {
        // ignore
      }
      setIsListening(false);
      return;
    }

    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRec) {
      setMicNote("Voice input requires Chrome, Safari, or Edge speech recognition support.");
      return;
    }

    stopSpeech();
    try {
      const rec = new SpeechRec();
      rec.lang = "en-IN";
      rec.interimResults = true;
      rec.continuous = false;
      recognitionRef.current = rec;

      rec.onstart = () => {
        setIsListening(true);
        setInterimText("");
      };
      rec.onresult = (event) => {
        let interim = "";
        let finalStr = "";
        for (let i = event.resultIndex; i < event.results.length; i += 1) {
          const transcript = event.results[i][0].transcript;
          if (event.results[i].isFinal) {
            finalStr += transcript;
          } else {
            interim += transcript;
          }
        }
        setInterimText(interim);
        if (finalStr.trim()) {
          setInterimText("");
          setIsListening(false);
          sendMessage(finalStr.trim(), true);
        }
      };
      rec.onerror = (ev) => {
        setIsListening(false);
        setInterimText("");
        if (ev.error === "not-allowed" || ev.error === "service-not-allowed") {
          setMicNote("Microphone permission denied. Enable mic access or type below.");
        } else if (ev.error !== "aborted") {
          setMicNote("Could not capture speech. Try again or type your question.");
        }
      };
      rec.onend = () => {
        setIsListening(false);
      };
      rec.start();
    } catch {
      setIsListening(false);
      setMicNote("Microphone could not be started in this browser context.");
    }
  };

  const handleGenderChange = (nextGender) => {
    setVoiceGender(nextGender);
    setMayaVoicePrefs({ gender: nextGender, autoSpeak });
    stopSpeech();
  };

  const handleAutoSpeakToggle = () => {
    const next = !autoSpeak;
    setAutoSpeak(next);
    setMayaVoicePrefs({ gender: voiceGender, autoSpeak: next });
    if (!next) stopSpeech();
  };

  return (
    <div className="no-print fixed bottom-5 right-5 z-50 flex flex-col items-end gap-3">
      {open && (
        <section
          role="dialog"
          aria-label="Maya Assistant"
          className="w-[calc(100vw-2rem)] sm:w-96 max-h-[75vh] bg-[#10131F]/95 backdrop-blur-2xl rounded-2xl shadow-2xl border border-white/10 flex flex-col overflow-hidden animate-in"
        >
          {/* Header */}
          <div className="px-4 py-3 bg-white/[0.03] border-b border-white/[0.07] flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span className="w-2 h-2 rounded-full bg-[#10B981] shadow-[0_0_8px_rgba(16,185,129,0.7)]" />
              <span className="text-sm font-semibold text-[#F8FAFC]">Maya</span>
            </div>

            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => {
                  setOpen(false);
                  onReplayTour();
                }}
                className="btn-glass inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-medium cursor-pointer"
              >
                <RotateCcw className="w-3 h-3 text-[#FB923C]" />
                Replay Tour
              </button>
              <button
                type="button"
                onClick={() => setOpen(false)}
                aria-label="Close Maya"
                className="p-1 rounded-lg text-[#8E94A8] hover:text-[#F8FAFC] hover:bg-white/[0.08] cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          </div>

          {/* Voice Settings Strip: Female | Male + Auto-speak + Active Voice Label */}
          <div className="px-4 py-2 bg-white/[0.02] border-b border-white/[0.06] flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1 surface-inset rounded-lg p-0.5 text-xs">
              <button
                type="button"
                onClick={() => handleGenderChange("female")}
                className={`px-2.5 py-1 rounded-md font-medium transition-colors cursor-pointer ${
                  voiceGender === "female"
                    ? "bg-white/14 text-[#F8FAFC] border border-white/10"
                    : "text-[#8E94A8] hover:text-[#F8FAFC]"
                }`}
              >
                Female
              </button>
              <button
                type="button"
                onClick={() => handleGenderChange("male")}
                className={`px-2.5 py-1 rounded-md font-medium transition-colors cursor-pointer ${
                  voiceGender === "male"
                    ? "bg-white/14 text-[#F8FAFC] border border-white/10"
                    : "text-[#8E94A8] hover:text-[#F8FAFC]"
                }`}
              >
                Male
              </button>
            </div>

            <button
              type="button"
              onClick={handleAutoSpeakToggle}
              aria-pressed={autoSpeak}
              className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-medium transition-colors cursor-pointer ${
                autoSpeak
                  ? "bg-violet-500/20 border border-violet-400/35 text-[#E9D5FF]"
                  : "surface-inset text-[#8E94A8] hover:text-[#F8FAFC]"
              }`}
            >
              {autoSpeak ? <Volume2 className="w-3 h-3" /> : <VolumeX className="w-3 h-3" />}
              Auto-speak
            </button>

            <div className="w-full text-[10px] text-[#64748B] truncate">
              Voice: {resolvedVoice.label}
            </div>
          </div>

          {/* Message List */}
          <div className="flex-1 overflow-y-auto p-4 space-y-3 bg-transparent">
            {messages.map((m) => (
              <div
                key={m.id}
                className={`flex flex-col ${m.role === "user" ? "items-end" : "items-start"}`}
              >
                <div
                  className={`max-w-[88%] rounded-2xl px-3.5 py-2.5 text-xs sm:text-sm leading-relaxed ${
                    m.role === "user"
                      ? "bg-gradient-to-br from-[#7C3AED] to-[#6D28D9] text-white rounded-br-xs shadow-[0_6px_18px_-6px_rgba(124,58,237,0.6)]"
                      : "surface-inset text-[#F8FAFC] rounded-bl-xs"
                  }`}
                >
                  <p>{m.text}</p>

                  {m.role === "maya" && (
                    <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
                      {m.suggested_page && m.suggested_label ? (
                        <button
                          type="button"
                          onClick={() => onNavigate(m.suggested_page)}
                          className="btn-glass inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-medium cursor-pointer"
                        >
                          {m.suggested_label}
                          <ArrowRight className="w-3 h-3 text-[#FB923C]" />
                        </button>
                      ) : (
                        <span />
                      )}

                      <button
                        type="button"
                        onClick={() =>
                          speakingMsgId === m.id ? stopSpeech() : speakText(m.id, m.text)
                        }
                        aria-label={speakingMsgId === m.id ? "Stop speaking" : "Speak reply"}
                        className="p-1 rounded-md text-[#8E94A8] hover:text-[#F8FAFC] hover:bg-white/[0.08] cursor-pointer"
                      >
                        {speakingMsgId === m.id ? (
                          <Square className="w-3.5 h-3.5 fill-current text-[#FB923C]" />
                        ) : (
                          <Volume2 className="w-3.5 h-3.5" />
                        )}
                      </button>
                    </div>
                  )}
                </div>
              </div>
            ))}

            {isListening && (
              <div className="rounded-xl bg-emerald-500/12 border border-emerald-500/25 text-emerald-300 px-3 py-2 text-xs flex items-center gap-2">
                <span className="w-2 h-2 rounded-full bg-[#10B981] animate-pulse shrink-0" />
                <span>{interimText || "Listening... speak your question"}</span>
              </div>
            )}

            {micNote && (
              <div className="rounded-xl bg-amber-500/12 border border-amber-500/25 text-amber-300 px-3 py-2 text-xs">
                {micNote}
              </div>
            )}
            <div ref={messagesEndRef} />
          </div>

          {/* Input Bar */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              sendMessage(input, false);
            }}
            className="p-2.5 bg-white/[0.03] border-t border-white/[0.07] flex items-center gap-1.5"
          >
            <button
              type="button"
              onClick={toggleMic}
              aria-label={isListening ? "Stop microphone" : "Start voice input"}
              className={`p-2 rounded-xl transition-colors cursor-pointer ${
                isListening
                  ? "bg-emerald-500/25 border border-emerald-400/40 text-emerald-200"
                  : "btn-glass text-[#F8FAFC]"
              }`}
            >
              {isListening ? <MicOff className="w-4 h-4" /> : <Mic className="w-4 h-4" />}
            </button>

            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask Maya..."
              aria-label="Ask Maya"
              className="flex-1 surface-inset rounded-xl px-3 py-2 text-sm text-[#F8FAFC] placeholder:text-[#64748B] focus:outline-none focus:ring-2 focus:ring-violet-500/45"
            />

            <button
              type="submit"
              disabled={isSending || !input.trim()}
              aria-label="Send message to Maya"
              className="btn-gradient-pill p-2 rounded-xl transition-colors cursor-pointer disabled:cursor-not-allowed"
            >
              <Send className="w-4 h-4" />
            </button>
          </form>
        </section>
      )}

      {/* Persistent Glowing Violet-Accent Glass Launcher */}
      <button
        id="maya-launcher-btn"
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="inline-flex items-center gap-2 rounded-full bg-[#151828]/88 backdrop-blur-xl border border-violet-400/40 hover:border-violet-300/70 text-[#F8FAFC] px-4 py-2.5 text-sm font-medium shadow-[0_0_26px_-4px_rgba(139,92,246,0.58)] hover:shadow-[0_0_32px_-2px_rgba(139,92,246,0.75)] transition-all active:scale-95 cursor-pointer"
      >
        <Sparkles className="w-3.5 h-3.5 text-[#C4B5FD]" />
        <MessageCircle className="w-4 h-4 text-[#F8FAFC]" />
        <span>Maya</span>
      </button>
    </div>
  );
}
