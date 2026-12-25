/** The words of the start page. ru.ts and uz.ts say the same in Russian and Uzbek. */
export const en = {
  meta: {
    title: "Ops Assistant: it does the work, you give the OK",
    description:
      "An assistant for people who run IT for other companies. It finds clients, tasks and runbooks, in chat or by voice, and asks before it changes anything.",
  },
  header: { language: "Language", signIn: "Sign in", open: "Open the assistant" },
  hero: {
    title: ["It does the work.", "You give the OK."],
    text: "Ops Assistant is for people who run IT for other companies. Write to it or talk to it: it finds clients, tasks and runbooks by itself, and asks you before it changes anything.",
  },
  replay: {
    label: "A recorded conversation",
    you: "You",
    assistant: "Assistant",
    states: {
      idle: "Done",
      listening: "Listening",
      hearing: "Hears you",
      transcribing: "Understanding…",
      thinking: "Thinking…",
      working: "Looking it up…",
      speaking: "Speaking",
      awaiting_approval: "Waiting for you",
    },
    question: "The card reader at Harbor Dental is dead, so please open an urgent ticket for Marcus.",
    hear: "Hear it",
    stop: "Stop",
    steps: "What the assistant did",
    lookups: [
      { label: "Look up Harbor Dental", summary: "Harbor Dental Group: 3 unfinished tasks" },
      { label: "Search tasks: “card reader”, for Harbor Dental", summary: "0 tasks" },
      { label: "Look up colleagues “Marcus”", summary: "1 colleague" },
    ],
    card: {
      needsOk: "Needs your OK",
      title: "Create the task “Card reader at Harbor Dental is dead” for Harbor Dental Group",
      facts: [
        { label: "Title", value: "Card reader at Harbor Dental is dead" },
        { label: "Client", value: "Harbor Dental Group" },
        { label: "Kind", value: "incident" },
        { label: "Priority", value: "urgent" },
        { label: "Assigned to", value: "Marcus Oyelaran (Service Desk)" },
        { label: "Team", value: "Service Desk" },
        {
          label: "Description",
          value:
            "Reported by Dana Whitfield: the card reader at Harbor Dental Group is dead. No further details were given.",
        },
      ],
      approve: "Approve",
      decline: "Decline",
      approved: "Created #1036",
      declined: "Declined. Nothing was created.",
      startOver: "Start over",
    },
    said: {
      asking: [
        "Shall I create the task “Card reader at Harbor Dental is dead” for Harbor Dental Group?",
        "Kind: incident. Priority: urgent. Assigned to: Marcus Oyelaran (Service Desk). The rest is on your screen.",
      ],
      approved: [
        "I opened urgent ticket ten thirty-six for Harbor Dental Group,",
        "assigned to Marcus Oyelaran.",
      ],
      declined: [
        "I didn’t create the ticket —",
        "the confirmation was declined.",
        "Tell me if you want anything changed, like a different assignee or priority.",
      ],
    },
    note: "Recorded with the real application on December 25, 2026, once with a yes and once with a no. The language model is DeepSeek Flash, and a computer speaks for both sides. The keys on this page change nothing.",
  },
  chat: {
    title: "Ask it like a colleague",
    text: "It searches your clients, tasks and documents, and shows every step it takes. When an answer comes from a runbook, it names the runbook and opens it at the right passage.",
    picture:
      "The chat. The assistant answers a question about the VPN from the runbook “VPN connection problems”.",
    facts: [
      {
        title: "It has your rights",
        text: "It sees what you may see, and nothing more. The database checks that a second time.",
      },
      {
        title: "In your language",
        text: "The whole application comes in English, Russian and Uzbek. Ask in one of them, and that is how it answers, even if the runbooks are in English.",
      },
      {
        title: "It waits for you",
        text: "Close the browser, and the answer still gets finished. A question that needs your OK can wait for days.",
      },
    ],
  },
  voice: {
    title: "Hands full? Just talk",
    text: "Hold a key while you speak, or leave the microphone open and talk as you would on the phone. It notices when you have finished, stops when you interrupt it, and takes a spoken “yes” or “no” as your decision.",
    history: "What was said stays in the history as text. The sound is not kept.",
    language:
      "By voice it works in English for now: the speech recognition and the voice that come with it know no other language.",
    picture: "The voice page on a phone. The assistant says that three tasks are overdue.",
  },
  permissions: {
    title: "The server decides, not the prompt",
    text: "A language model can be talked into things. So here it can only suggest. The server checks what you may do, asks for your OK, and does exactly what it has shown you. If something has changed in the meantime, it does nothing and asks again.",
    onItsOwn: {
      title: "On its own",
      items: [
        "Find clients and contacts",
        "Find tasks",
        "Find the answer in documents",
        "Sum up what happened",
        "See who has time",
      ],
    },
    asksFirst: {
      title: "Asks first",
      items: ["Create or change a task", "Write a note", "Start a workflow"],
    },
    more: "That is how it begins. Administrators set it for every role and for single people, and every step is in an audit log that nobody can edit.",
    picture: "The permissions in the admin area: for each role, whether the assistant asks first.",
  },
  building: {
    title: "What happens in the pause",
    text: "In the recording, {seconds} seconds pass between the last word of the question and the first word of the answer. This is where they go:",
    pause: {
      listens: "Makes sure that you have finished",
      writes: "Whisper writes down what you said",
      thinks: "The model decides what to look up",
      looksUp: "Three lookups in the database, all at once",
      prepares: "The model prepares the ticket",
      speaks: "Pocket TTS starts to speak",
    },
    seconds: "s",
    here: "On one laptop",
    model: "At the language model",
    note: "Everything except the language model ran on one laptop, an Apple M1 Pro, without its graphics processor. Questions that only need an answer took 2.5 to 4.4 seconds.",
    parts: {
      title: "What it is made of",
      items: [
        { label: "Pages", value: "Next.js 15, React 19, TypeScript, Tailwind CSS 4" },
        { label: "Server", value: "Python 3.12, FastAPI, SQLAlchemy" },
        { label: "Data", value: "PostgreSQL 17 with pgvector and row-level security, Redis" },
        {
          label: "Language model",
          value: "Tested with DeepSeek. There are connections for Claude, OpenAI and a model of your own.",
        },
        { label: "Speech", value: "Silero VAD, Whisper and Pocket TTS, on your own server" },
        { label: "Background work", value: "ARQ" },
        { label: "Operation", value: "Docker Compose, Nginx" },
        {
          label: "Tests",
          value: "More than 1,100 automatic ones, some of which talk to it in a real browser",
        },
      ],
    },
  },
  closing: {
    title: "Your turn",
    text: "Accounts are by invitation. The administrator of your company sends you the link.",
  },
  footer: {
    invented: "Fernhollow IT Services, its clients and all the people in the pictures are invented.",
    voices:
      "Voices in the recording: [Pocket TTS](https://github.com/kyutai-labs/pocket-tts) by Kyutai ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)) with [“anna” and “paul”](https://huggingface.co/kyutai/tts-voices) from the VCTK corpus, University of Edinburgh (CC BY 4.0).",
  },
};

export type Texts = typeof en;
