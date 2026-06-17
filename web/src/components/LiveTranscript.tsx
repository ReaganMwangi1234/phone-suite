import type { TranscriptTurn } from "../types";

export default function LiveTranscript({ turns }: { turns: TranscriptTurn[] }) {
  if (turns.length === 0) return null;

  return (
    <div className="space-y-2 rounded-lg border border-gray-200 bg-white p-4">
      {turns.map((turn, i) => {
        const isAi = turn.speaker === "ai";
        return (
          <div
            key={`${turn.ts}-${i}`}
            className={`flex ${isAi ? "justify-start" : "justify-end"}`}
          >
            <div
              className={`max-w-[80%] rounded-lg px-3 py-2 text-sm ${
                isAi
                  ? "bg-indigo-50 text-indigo-900"
                  : "bg-gray-100 text-gray-800"
              }`}
            >
              <div className="text-xs font-medium uppercase tracking-wide opacity-60">
                {turn.speaker}
              </div>
              {turn.text}
            </div>
          </div>
        );
      })}
    </div>
  );
}
