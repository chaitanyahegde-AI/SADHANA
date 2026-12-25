import { useEffect, useState } from "react";
import { api } from "./api.js";
import { useToast } from "./Toast.jsx";
import ChatList, { ChatForm } from "./ChatList.jsx";
import NotifyMe from "./NotifyMe.jsx";

const POLL_MS = 20000;

// Customer side: the message thread on the order page (/track/<token>).
export default function Chat({ initial }) {
  const [messages, setMessages] = useState(initial.messages);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const toast = useToast();

  useEffect(() => {
    const t = setInterval(() => {
      if (document.hidden) return;
      api(initial.api).then((d) => d && d.messages && setMessages(d.messages)).catch(() => {});
    }, POLL_MS);
    return () => clearInterval(t);
  }, [initial.api]);

  async function send() {
    setBusy(true);
    try {
      const d = await api(initial.api, { body: text });
      if (!d.ok) throw new Error(d.message);
      setMessages(d.messages);
      setText("");
    } catch (e) {
      toast({ text: e.message, tone: "error" });
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <NotifyMe pushKey={initial.push_key} apiUrl={initial.push_api} />
      <ChatList messages={messages} viewer="customer" storeName={initial.store_name} />
      <ChatForm id="chat-input" value={text} setValue={setText} onSend={send} busy={busy}
        placeholder={"Write to " + (initial.store_name || "us") + "... (Enter to send)"} />
      <p className="small muted" style={{ margin: "8px 0 0" }}>We usually reply within a few hours. Replies appear here; keep this page bookmarked.</p>
    </>
  );
}
