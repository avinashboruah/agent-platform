import { parseInlineBold, parseReplyBlocks } from "../shared/utils/chatReply";

function renderInline(text: string) {
  return parseInlineBold(text).map((seg, i) =>
    seg.bold ? (
      <strong key={i} className="font-semibold text-app-text">
        {seg.text}
      </strong>
    ) : (
      <span key={i}>{seg.text}</span>
    ),
  );
}

export function FormattedReply({ text }: { text: string }) {
  const blocks = parseReplyBlocks(text);
  return (
    <div className="space-y-1.5">
      {blocks.map((block, idx) =>
        block.kind === "list" ? (
          <ul key={idx} className="list-disc pl-4 space-y-1 text-app-text">
            {block.items.map((item, j) => (
              <li key={j}>{renderInline(item)}</li>
            ))}
          </ul>
        ) : (
          <p key={idx}>{renderInline(block.content)}</p>
        ),
      )}
    </div>
  );
}
