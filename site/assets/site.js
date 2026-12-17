/* Pehi-Clip landing — vanilla JS, no dependencies. */
(function () {
  "use strict";

  var root = document.documentElement;
  var reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

  /* ------------------------------------------------------------------ */
  /* Copy (EN / FR)                                                      */
  /* ------------------------------------------------------------------ */
  var DICT = {
    en: {
      skipLink: "Skip to content",
      navAria: "Primary",
      navProblem: "The problem",
      navPipeline: "Pipeline",
      navApp: "In the app",
      navStart: "Run it",
      navFaq: "FAQ",
      langAria: "Language",
      navRun: "Run it locally",
      navMenu: "Menu",
      heroEyebrow: "Open source · MIT · local-first",
      heroTitleHtml:
        '<span class="h1-line">Cutting is easy.</span><span class="h1-line"><em>Understanding</em></span><span class="h1-line">is the craft.</span>',
      heroLede:
        "Pehi-Clip reads a four-hour stream, finds the passages that stand on their own, verifies every quote, and cuts vertical subtitled clips at the sentence — not at the nearest thirty-second mark.",
      heroCtaPrimary: "Run it on your machine",
      heroCtaSecondary: "See the pipeline",
      heroMeta1: "MIT license",
      heroMeta2: "Python 3.12+",
      heroMeta3: "Whisper runs locally",
      heroMeta4: "No account",
      heroCmdCopyAria: "Copy command",
      crStatus: "Analysis complete",
      crMomentLabel: "Detected moment",
      crOfThree: "3 moments",
      crMomentGroup: "Choose a moment",
      crAnchorLabel: "Sentence anchor",
      crWhyLabel: "Why it scores",
      crFigureCaption:
        "Interactive preview: three detected moments, one selected transcript anchored at the sentence, and its vertical clip with animated word-by-word captions.",
      crReplay: "Replay caption",
      tick1: "Word-level timestamps",
      tick2: "Verified quotes",
      tick3: "Sentence-anchored cuts",
      tick4: "9:16 · 4:5 · 1:1 · 16:9",
      tick5: "9 subtitle presets",
      tick6: "YouTube + TikTok",
      tick7: "MIT license",
      tick8: "EN / FR",
      tickerPause: "Pause ticker",
      tickerPlay: "Play ticker",
      problemMarkerLabel: "01 · The problem",
      problemTitleHtml: "A thirty-second slicer doesn’t <em>listen.</em>",
      problemBody:
        "Fixed-grid cuts land mid-sentence, drop the setup, and orphan the punchline. Pehi-Clip starts from the transcript: it finds a moment that stands on its own, then snaps both ends to the sentence — never to the nearest thirty-second mark.",
      probCardALabel: "Fixed 30 s grid",
      probCardATitle: "Cut on the clock",
      probCardACaption:
        "The blade lands where the timer says so — even in the middle of a word.",
      probFragA1: "…you need a degree",
      probFragA2: "to",
      probFragB1: "succeed",
      probFragB2: "in business. That’s…",
      probCut: "cut 01:00:00",
      probABad1: "cut mid-sentence",
      probABad2: "setup missing",
      probABad3: "payoff lost",
      probCardBLabel: "Pehi-Clip",
      probCardBTitle: "Cut at the sentence",
      probCardBCaption:
        "Whole sentences, contextual margins, and a complete sequence from setup to payoff.",
      probKeepBefore: "…and that’s what I tell them: ",
      probKeepQuote:
        "People think you need a degree to succeed in business. That’s false.",
      probMarginIn: "+0.35 s in",
      probAnchorLabel: "sentence anchor",
      probMarginOut: "+0.60 s out",
      probBGood1: "whole sentences",
      probBGood2: "contextual margins",
      probBGood3: "complete sequence",
      probStatMinLabel: "Minimum length",
      probStatTargetLabel: "Target duration",
      probStatCapLabel: "Hard cap",
      probStatDropLabel: "Stories truncated",

      pipelineMarkerLabel: "02 · The pipeline",
      pipelineTitleHtml:
        "From a four-hour stream to a clip that <em>stands alone.</em>",
      pipelineBody:
        "Six stages. The model proposes; the code verifies, anchors and scores. Nothing reaches the render until a quote has been found word for word in the transcript.",
      pipelineTabsAria: "Pipeline stages",
      pipe1Tab: "Import",
      pipe1Hint: "File or link",
      pipe1Linked: "Linked",
      pipe1Source: "source",
      pipe1Audio: "audio",
      pipe1Title: "File or link. The original never moves.",
      pipe1Body:
        "Drop a local video or paste a link (yt-dlp, 1080p max, no playlist). ffprobe reads duration, dimensions and fps; a symlink lands in the project folder and audio is extracted as 16 kHz mono PCM.",
      pipe1Spec: "symlink · never copied",
      pipe2Tab: "Transcribe",
      pipe2Hint: "Word-level timing",
      pipe2WordsHtml:
        '<span class="wt"><b>People</b><i>00:01.24</i></span><span class="wt"><b>think</b><i>00:01.42</i></span><span class="wt"><b>you</b><i>00:01.61</i></span><span class="wt"><b>need</b><i>00:01.78</i></span><span class="wt"><b>a</b><i>00:01.92</i></span><span class="wt is-hero-word"><b>degree</b><i>00:02.10</i></span><span class="wt"><b>to</b><i>00:02.42</i></span><span class="wt"><b>succeed</b><i>00:02.55</i></span>',
      pipe2Vad: "VAD on",
      pipe2Title: "Local faster-whisper. Every word has a timecode.",
      pipe2Body:
        "faster-whisper runs on your machine with VAD and word timestamps. Results are cached by file fingerprint, model and language — transcribe once, re-analyze freely. On an M1: 53 s of audio in 11.1 s.",
      pipe2Spec: "CPU or MPS (experimental)",
      pipe3Tab: "Understand",
      pipe3Hint: "Three passes",
      pipe3Overlap: "90 s overlap",
      pipe3NoPrompt: "a 4 h video never goes in one prompt",
      pipe3Pass1: "Local pass",
      pipe3Pass1Val: "Candidates proposed block by block",
      pipe3Pass1Pill: "3 kept",
      pipe3Pass2: "Guardrail",
      pipe3Pass2Val: "Any quote not verbatim in the block is rejected",
      pipe3Pass2Pill: "1 rejected",
      pipe3Pass3: "Completeness + ranking",
      pipe3Pass3Val: "Adds a missing setup or payoff, merges duplicates",
      pipe3Pass3Pill: "ranked",
      pipe3Title: "A four-hour video never goes in one prompt.",
      pipe3Body:
        "The transcript is cut into ~6,000-character windows with 90 s overlap. A local pass proposes candidates; a guardrail rejects any quote that is not verbatim in the block. A completeness pass adds a missing setup or payoff, then a global pass dedupes and ranks.",
      pipe3Spec: "verbatim quotes",
      pipe3Spec2: "server-side score",
      pipe4Tab: "Anchor",
      pipe4Hint: "Cut at the sentence",
      pipe4Quote:
        "People think you need a degree to succeed in business. That’s false.",
      pipe4Bounds: "sentence bounds",
      pipe4SpecMin: "12 s min · whole sentences",
      pipe4SpecTarget: "90 s target",
      pipe4SpecMax: "95 s max · else dropped",
      pipe4Title: "Both ends snap to the real sentence.",
      pipe4Body:
        "The quote is located word by word, then the bounds move to the start and end of the sentence — even when Whisper split it across segments. A 0.35 s pre-roll and 0.60 s post-roll never spill onto a neighbouring word. The 12 s minimum is reached with whole sentences; past 95 s, the moment is dropped, not truncated.",
      pipe4SpecDrop: "drop, never truncate",
      pipe5Tab: "Render",
      pipe5Hint: "One ffmpeg pass",
      pipe5Spec: "face tracking · blurred fallback",
      pipe5Hook: "The degree doesn’t make the dealer",
      pipe5CapHtml: "<span>THAT’S</span> <b>FALSE.</b>",
      pipe5Title: "One ffmpeg pass. Faces framed, words animated.",
      pipe5Body:
        "OpenCV samples frames and follows the dominant face with a smoothed median trajectory; under 40% reliable frames, the whole frame stays visible over a blurred background. Word-by-word ASS subtitles, hook, watermark and progress bar are baked in a single pass.",
      pipe5Spec2: "28 s clip rendered in 11.7 s",
      pipe6Tab: "Publish",
      pipe6Hint: "YouTube + TikTok",
      pipe6YtNote:
        "Native publishAt · private until 18:00, public on time even if Pehi-Clip is off",
      pipe6YtStatus: "Scheduled",
      pipe6TtNote: "Draft to inbox · finish the post from your phone",
      pipe6TtStatus: "Draft",
      pipe6Note:
        "TikTok scheduled uploads run on the local worker: Pehi-Clip must be running at the deadline.",
      pipe6Title: "Schedule it, or send it as a draft.",
      pipe6Body:
        "YouTube uploads immediately or uses native publishAt — the video goes public on time even if Pehi-Clip is stopped. TikTok publishes direct or drops the MP4 into your inbox as a draft. Both are optional; rendered clips stay local.",
      pipe6Spec: "resumable upload",

      appMarkerLabel: "03 · In the app",
      appTitleHtml: "Everything between the <em>idea</em> and the upload.",
      appBody:
        "One local interface: moments ranked and explained, cuts you can trim, subtitles you can rewrite word by word, a real preview, and a render button that does what it says.",
      bA_Eyebrow: "Live preview",
      bA_Title: "Nine ways to make a word land.",
      bA_Body:
        "Pick a preset. Every style is a real animated ASS layout rendered in one ffmpeg pass — then tunable per clip.",
      bA_StageMeta: "Preview · 9:16",
      bA_StageEdit: "Rendered · 1080×1920",
      bA_GroupAria: "Subtitle presets",
      bA_Note:
        "Each preset is a baseline: animation, highlight, position, accent hue, size and words per line can be overridden per clip.",
      presetReplay: "Replay caption",
      bB_Eyebrow: "Server-side scoring",
      bB_Title: "The model proposes. The code scores.",
      bB_Body:
        "Each criterion is rated 0–10 by the model, then weighted here — never by the model.",
      bB_ScoreAria: "Example score: 84 out of 100",
      bB_ScoreMetaHtml: "Example · moment 01<br />score / 100",
      critControversy: "Controversy potential",
      critEmotion: "Emotional intensity",
      critReaction: "Reaction potential",
      critOriginality: "Originality / surprise",
      critStandalone: "Standalone value",
      critInformative: "Informative value",
      bC_Eyebrow: "Guardrail",
      bC_Title: "If it isn’t in the transcript, it doesn’t exist.",
      bC_Body:
        "Every quote the model returns is matched word for word. A miss is rejected; timecodes never come from the model.",
      bC_OkQuote: "“People think you need a degree to succeed in business.”",
      bC_OkNote: "verbatim — matched at 01:12:40",
      bC_BadQuote: "“Diplomas are completely useless.”",
      bC_BadNote: "rejected — not found in block",
      bD_Eyebrow: "9:16 reframing",
      bD_Title: "Faces stay in frame — or nothing is cropped.",
      bD_Body:
        "OpenCV samples frames, smooths the trajectory and tracks the dominant face. Below 40% consistent detection, the full frame stays over a blur.",
      bD_Face: "face 0.91",
      bD_NoteHtml: "smoothed median<br />auto crop",
      bE_Eyebrow: "Word-level edits",
      bE_Title: "Fix a line without retranscribing.",
      bE_Body:
        "Rewrite subtitles line by line in the editor. Corrections are stored at word level and reapplied on the next render, whatever words-per-line you choose.",
      bE_LineLabel: "Line 02",
      bE_Mode: "edit mode",
      bE_LineHtml: 'degree to <span class="edit-word is-fixed">succeed</span> in business',
      bE_Saved: "saved as word-level edit · survives 2 → 5 words/line",
      bF_Eyebrow: "Publishing",
      bF_Title: "On time, on both platforms.",
      bF_Body: "Queue a rendered clip to YouTube or TikTok without leaving the editor.",
      bF_YtNote:
        "Native publishAt — uploads private, goes public on time even if Pehi-Clip is stopped.",
      bF_YtPill: "Native schedule",
      bF_TtNote:
        "Publish directly, or send the MP4 to your TikTok inbox and finish from your phone.",
      bF_TtPill: "Direct or draft",
      bF_Foot:
        "Default YouTube quota ≈ 6 uploads/day. Scheduled TikTok uploads run on the local worker.",
      bG_Eyebrow: "Measured on an M1 · 8 cores · 16 GB",
      bG_Title: "Laptop speed, not slideware.",
      bG_Stat1Label: "Real-time transcription",
      bG_Stat1Sub: "Whisper small int8 · 53 s of audio in 11.1 s",
      bG_Stat2Label: "28 s clip render",
      bG_Stat2Sub: "1080×1920, blurred background, one pass",
      bG_Stat3Label: "For a 4 h stream",
      bG_Stat3Sub: "transcription on this machine; analysis takes minutes",
      bG_Note: "A 4-hour stream is a batch job, not a single prompt.",

      ifaceMarkerLabel: "04 · The interface",
      ifaceTitleHtml: "Look inside the <em>cut room.</em>",
      ifaceBody:
        "Dashboard, detected moments, clip editor. React 19 on the front, FastAPI and SQLite behind — one process on 127.0.0.1:8720.",
      shot1Alt:
        "Pehi-Clip dashboard showing stats, recent projects and processing state.",
      shot1Title: "Dashboard",
      shot1Desc: "Stats, recent projects, processing state.",
      shot2Alt:
        "Project view showing detected moments with their score, category, quote and justification.",
      shot2Title: "Detected moments",
      shot2Desc: "Score, category, quote and justification; filter and pick.",
      shot3Alt:
        "Clip editor with 9:16 preview, subtitle preset controls, cut points and a render panel.",
      shot3Title: "The clip editor",
      shot3Desc: "Cut points, format, framing, subtitles, preview, render, publish.",
      ifaceNote:
        "Actual screenshots of Pehi-Clip v0.1 — shown in French; the interface switches EN / FR.",

      startMarkerLabel: "05 · Run it locally",
      startTitleHtml: "From stream to clip in <em>five</em> commands.",
      startBody:
        "Requirements: Python 3.12+, uv, ffmpeg 7 with libass, Node 20+, and about 2 GB free for the Whisper model and node_modules.",
      startTabsAria: "Ways to run Pehi-Clip",
      startTab1: "From source",
      startTab2: "Docker",
      startTab3: "Wheel",
      startTab4: "CLI",
      codeBar1: "shell · from source",
      codeBar2: "shell · docker",
      codeBar3: "shell · wheel",
      codeBar4: "shell · cli",
      startNoteSource:
        "For development, cd web && npm run dev serves the interface on :5173 and proxies /api.",
      startNoteDocker:
        "Media, SQLite and the Whisper model stay in the /data volume. The image bundles ffmpeg with libass and Liberation/DejaVu fonts.",
      startNoteWheel:
        "The wheel embeds the compiled interface — no Node needed on the target machine.",
      startNoteCli:
        "Same pipeline, no browser. PEHI_LANG=fr or --lang en switches the output.",
      fact1Title: "No account, no telemetry",
      fact1Body:
        "SQLite, media and caches stay in data/ on your machine. Nothing is sent anywhere unless you configure an AI provider.",
      fact2Title: "No AI key? Run it in mock mode.",
      fact2Body:
        "uv run pehi analyze video.mp4 --mock runs the whole pipeline with local heuristics — deterministic and free.",
      fact3Title: "Any provider, switched live",
      fact3Body:
        "OpenCode Go, DeepSeek, any OpenAI-compatible endpoint, or offline mode. Change it in Settings → Intelligence without restarting.",
      fact4Title: "MIT licensed, truly",
      fact4Body:
        "Use it commercially, modify it, self-host it. Keep the copyright notice; pull requests are welcome.",
      startGithub: "View on GitHub",
      startReadme: "Read the README",
      startReq: "Python 3.12+ · uv · ffmpeg 7 with libass · Node 20+ · ~2 GB free",
      copyLabel: "Copy",
      copiedLabel: "Copied",
      copyFailedLabel: "Select & copy",
      copyAria: "Copy commands",
      copiedAnnounce: "Commands copied to clipboard.",
      copyFailedAnnounce:
        "Could not copy automatically. Select the commands and copy them.",

      faqMarkerLabel: "06 · Questions",
      faqTitleHtml: "The answers, <em>straight.</em>",
      faqBody:
        "Including the real limits. If something is still unclear, the issue tracker is the place.",
      faqStill: "Open an issue on GitHub",
      q1: "Is Pehi-Clip really free and open source?",
      a1: "Yes. MIT license: use it commercially, modify it and self-host it. The only condition is keeping the copyright and permission notice in copies or substantial portions of the software.",
      q2: "Does my video leave my machine?",
      a2: "The media stays local and Whisper runs locally. When AI analysis is enabled, transcript blocks are sent to the provider you configured (OpenCode Go, DeepSeek or any OpenAI-compatible endpoint). Use --mock or offline mode for zero external calls.",
      q3: "Do I need an AI key to try it?",
      a3: "No. --mock runs a deterministic local heuristic so the whole pipeline works without a key. Real analysis is better at picking moments; configure it in .env or in Settings → Intelligence, where you can test the connection and load models.",
      q4: "Why was a long moment dropped instead of shortened?",
      a4: "Because a truncated story is worse than no story. The target is 90 s and the API/render tolerance is 95 s; past that, the moment is dropped. Raise CLIP_MAX_S or trim it by hand in the editor. The 12 s minimum is reached by adding whole sentences, never by cutting one.",
      q5: "Where are my API keys stored?",
      a5: "In your local database (data/pehi.sqlite) or .env, never in the cloud. The API only returns a masked suffix. Do not share that SQLite file if it contains keys: like a local .env, they are stored in plaintext.",
      q6: "Does it work without a GPU?",
      a6: "Yes. Whisper runs on CPU with int8 by default; WHISPER_DEVICE=mps is available on Apple silicon and roughly 2× faster. Rendering uses ffmpeg; face detection uses OpenCV on CPU.",
      q7: "How many clips can I publish a day?",
      a7: "On YouTube, the default API quota allows about six uploads per day (1,600 units each out of 10,000). TikTok scheduling is handled by the local worker, so Pehi-Clip must be running at that time; unaudited TikTok apps can only post privately directly — use draft mode to finish from the app.",
      q8: "Which languages does it speak?",
      a8: "The interface, API messages and CLI are English and French. Transcription handles the languages Whisper supports; set LANGUAGE (empty = auto-detect). AI titles and descriptions follow the transcript language.",

      ctaEyebrow: "Open source · MIT · no telemetry",
      ctaTitleHtml:
        '<span class="h1-line">Stop cutting at random.</span><span class="h1-line"><em>Find the moment.</em></span>',
      ctaBody:
        "Clone it, run it on your machine, and put a four-hour stream through its paces. If a cut lands wrong, open an issue.",
      ctaPrimary: "Get Pehi-Clip on GitHub",
      ctaSecondary: "Back to quickstart",
      footTagline:
        "Open-source, local-first clip studio. Reads the stream, keeps the story.",
      footProject: "Project",
      footReadme: "README",
      footLicense: "MIT License",
      footIssues: "Issues",
      footProduct: "Product",
      footState: "State",
      footVersion: "Version 0.1.0",
      footLocal: "Runs on 127.0.0.1",
      footNoTelemetry: "No telemetry",
      footBilingual: "EN / FR",
      footCopy: "MIT License · © 2026 Pehi-Clip contributors"
    },

    fr: {
      skipLink: "Aller au contenu",
      navAria: "Navigation principale",
      navProblem: "Le problème",
      navPipeline: "Pipeline",
      navApp: "Dans l’app",
      navStart: "Lancer",
      navFaq: "FAQ",
      langAria: "Langue",
      navRun: "Lancer en local",
      navMenu: "Menu",
      heroEyebrow: "Open source · MIT · 100 % local",
      heroTitleHtml:
        '<span class="h1-line">Découper, c’est facile.</span><span class="h1-line"><em>Comprendre</em>,</span><span class="h1-line">c’est le métier.</span>',
      heroLede:
        "Pehi-Clip lit un live de quatre heures, repère les passages qui tiennent debout, vérifie chaque citation et découpe des clips verticaux sous-titrés à la phrase — pas au trentième de seconde le plus proche.",
      heroCtaPrimary: "Lancer sur votre machine",
      heroCtaSecondary: "Voir le pipeline",
      heroMeta1: "Licence MIT",
      heroMeta2: "Python 3.12+",
      heroMeta3: "Whisper en local",
      heroMeta4: "Aucun compte",
      heroCmdCopyAria: "Copier la commande",
      crStatus: "Analyse terminée",
      crMomentLabel: "Passage détecté",
      crOfThree: "3 passages",
      crMomentGroup: "Choisir un passage",
      crAnchorLabel: "Ancre sur la phrase",
      crWhyLabel: "Pourquoi ça compte",
      crFigureCaption:
        "Aperçu interactif : trois passages détectés, une transcription calée sur la phrase, et son clip vertical aux sous-titres animés mot à mot.",
      crReplay: "Rejouer les sous-titres",
      tick1: "Horodatage mot à mot",
      tick2: "Citations vérifiées",
      tick3: "Coupes calées sur la phrase",
      tick4: "9:16 · 4:5 · 1:1 · 16:9",
      tick5: "9 styles de sous-titres",
      tick6: "YouTube + TikTok",
      tick7: "Licence MIT",
      tick8: "EN / FR",
      tickerPause: "Mettre le bandeau en pause",
      tickerPlay: "Relancer le bandeau",
      problemMarkerLabel: "01 · Le problème",
      problemTitleHtml: "Un découpeur de trente secondes n’<em>écoute pas.</em>",
      problemBody:
        "Une grille fixe coupe au milieu d’une phrase, oublie l’amorce et laisse tomber la chute. Pehi-Clip part de la transcription : il trouve un moment qui tient debout, puis cale les deux bornes sur la phrase — jamais sur le trentième de seconde le plus proche.",
      probCardALabel: "Grille fixe 30 s",
      probCardATitle: "Couper à l’horloge",
      probCardACaption:
        "La lame tombe là où le minuteur l’ordonne — même au milieu d’un mot.",
      probFragA1: "…il faut un diplôme",
      probFragA2: "pour",
      probFragB1: "réussir",
      probFragB2: "dans le commerce. C’est…",
      probCut: "coupe 01:00:00",
      probABad1: "coupe au milieu d’une phrase",
      probABad2: "amorce manquante",
      probABad3: "chute perdue",
      probCardBLabel: "Pehi-Clip",
      probCardBTitle: "Couper à la phrase",
      probCardBCaption:
        "Phrases entières, marges de contexte et séquence complète de l’amorce à la chute.",
      probKeepBefore: "…et c’est ce que je leur dis : ",
      probKeepQuote:
        "Les gens pensent qu’il faut absolument un diplôme pour réussir dans le commerce. C’est faux.",
      probMarginIn: "+0,35 s avant",
      probAnchorLabel: "ancre sur la phrase",
      probMarginOut: "+0,60 s après",
      probBGood1: "phrases entières",
      probBGood2: "marges de contexte",
      probBGood3: "séquence complète",
      probStatMinLabel: "Durée minimale",
      probStatTargetLabel: "Durée cible",
      probStatCapLabel: "Plafond",
      probStatDropLabel: "Histoires tronquées",

      pipelineMarkerLabel: "02 · Le pipeline",
      pipelineTitleHtml:
        "D’un live de quatre heures à un clip qui <em>tient debout seul.</em>",
      pipelineBody:
        "Six étapes. Le modèle propose ; le code vérifie, ancre et note. Rien n’atteint le rendu tant qu’une citation n’a pas été retrouvée mot pour mot dans la transcription.",
      pipelineTabsAria: "Étapes du pipeline",
      pipe1Tab: "Importer",
      pipe1Hint: "Fichier ou lien",
      pipe1Linked: "Lié",
      pipe1Source: "source",
      pipe1Audio: "audio",
      pipe1Title: "Fichier ou lien. L’original ne bouge jamais.",
      pipe1Body:
        "Déposez une vidéo locale ou collez un lien (yt-dlp, 1080p max, sans playlist). ffprobe lit la durée, les dimensions et le fps ; un lien symbolique arrive dans le dossier du projet et l’audio est extrait en PCM mono 16 kHz.",
      pipe1Spec: "lien symbolique · jamais copié",
      pipe2Tab: "Transcrire",
      pipe2Hint: "Horodatage mot à mot",
      pipe2WordsHtml:
        '<span class="wt"><b>Les</b><i>00:01.24</i></span><span class="wt"><b>gens</b><i>00:01.42</i></span><span class="wt"><b>pensent</b><i>00:01.61</i></span><span class="wt"><b>qu’il</b><i>00:01.78</i></span><span class="wt"><b>faut</b><i>00:01.92</i></span><span class="wt"><b>un</b><i>00:02.10</i></span><span class="wt is-hero-word"><b>diplôme</b><i>00:02.30</i></span><span class="wt"><b>pour</b><i>00:02.50</i></span><span class="wt"><b>réussir</b><i>00:02.62</i></span>',
      pipe2Vad: "VAD activé",
      pipe2Title: "faster-whisper en local. Chaque mot a son timecode.",
      pipe2Body:
        "faster-whisper tourne sur votre machine avec VAD et horodatage mot à mot. Les résultats sont mis en cache par empreinte de fichier, modèle et langue — on transcrit une fois, on analyse autant de fois qu’on veut. Sur un M1 : 53 s d’audio en 11,1 s.",
      pipe2Spec: "CPU ou MPS (expérimental)",
      pipe3Tab: "Comprendre",
      pipe3Hint: "Trois passes",
      pipe3Overlap: "90 s de recouvrement",
      pipe3NoPrompt: "un live de 4 h n’entre jamais dans un seul prompt",
      pipe3Pass1: "Passe locale",
      pipe3Pass1Val: "Des candidats proposés bloc par bloc",
      pipe3Pass1Pill: "3 retenus",
      pipe3Pass2: "Garde-fou",
      pipe3Pass2Val: "Toute citation absente du bloc est rejetée",
      pipe3Pass2Pill: "1 rejeté",
      pipe3Pass3: "Complétude + classement",
      pipe3Pass3Val: "Ajoute une amorce ou une chute manquante, fusionne les doublons",
      pipe3Pass3Pill: "classés",
      pipe3Title: "Une vidéo de quatre heures n’entre jamais dans un seul prompt.",
      pipe3Body:
        "La transcription est découpée en blocs d’environ 6 000 caractères, avec 90 s de chevauchement. Une passe locale propose des candidats ; un garde-fou rejette toute citation absente du bloc. Une passe de complétude ajoute une amorce ou une chute manquante, puis une passe globale dédoublonne et classe.",
      pipe3Spec: "citations mot pour mot",
      pipe3Spec2: "score calculé côté serveur",
      pipe4Tab: "Ancrer",
      pipe4Hint: "Couper à la phrase",
      pipe4Quote:
        "Les gens pensent qu’il faut absolument un diplôme pour réussir dans le commerce. C’est faux.",
      pipe4Bounds: "bornes de la phrase",
      pipe4SpecMin: "12 s min · phrases entières",
      pipe4SpecTarget: "90 s cible",
      pipe4SpecMax: "95 s max · sinon abandonné",
      pipe4Title: "Les deux bornes se calent sur la vraie phrase.",
      pipe4Body:
        "La citation est localisée mot à mot, puis les bornes glissent au début et à la fin de la phrase — même quand Whisper l’a coupée en plusieurs segments. Une marge de 0,35 s avant et 0,60 s après ne déborde jamais sur le mot voisin. Le minimum de 12 s s’atteint par phrases entières ; au-delà de 95 s, le moment est abandonné, pas tronqué.",
      pipe4SpecDrop: "abandonné, jamais tronqué",
      pipe5Tab: "Rendre",
      pipe5Hint: "Une passe ffmpeg",
      pipe5Spec: "suivi du visage · repli flou",
      pipe5Hook: "Le diplôme ne fait pas le négociant",
      pipe5CapHtml: "<span>C’EST</span> <b>FAUX.</b>",
      pipe5Title: "Une passe ffmpeg. Visages cadrés, mots animés.",
      pipe5Body:
        "OpenCV échantillonne des images et suit le visage dominant avec une trajectoire médiane lissée ; sous 40 % d’images fiables, l’image entière reste visible sur un fond flou. Sous-titres ASS mot à mot, accroche, filigrane et barre de progression sont gravés en une seule passe.",
      pipe5Spec2: "clip de 28 s rendu en 11,7 s",
      pipe6Tab: "Publier",
      pipe6Hint: "YouTube + TikTok",
      pipe6YtNote:
        "publishAt natif · privée jusqu’à 18:00, publique à l’heure dite même si Pehi-Clip est éteint",
      pipe6YtStatus: "Programmé",
      pipe6TtNote: "Brouillon dans l’inbox · fin de la publication sur téléphone",
      pipe6TtStatus: "Brouillon",
      pipe6Note:
        "Les envois TikTok programmés tournent sur le worker local : Pehi-Clip doit être lancé à l’échéance.",
      pipe6Title: "Programmez-le, ou envoyez-le en brouillon.",
      pipe6Body:
        "YouTube publie tout de suite ou utilise publishAt : la vidéo devient publique à l’heure dite même si Pehi-Clip est éteint. TikTok publie directement ou dépose le MP4 dans votre boîte de réception en brouillon. Les deux sont optionnels ; les clips rendus restent en local.",
      pipe6Spec: "envoi reprenable",

      appMarkerLabel: "03 · Dans l’app",
      appTitleHtml: "Tout entre l’<em>idée</em> et la mise en ligne.",
      appBody:
        "Une seule interface locale : moments classés et justifiés, coupes ajustables, sous-titres réécrits mot à mot, aperçu réel, et un bouton de rendu qui fait ce qu’il dit.",
      bA_Eyebrow: "Aperçu en direct",
      bA_Title: "Neuf façons de faire atterrir un mot.",
      bA_Body:
        "Choisissez un style. Chacun est une vraie mise en page ASS animée, rendue en une passe ffmpeg — puis réglable clip par clip.",
      bA_StageMeta: "Aperçu · 9:16",
      bA_StageEdit: "Rendu · 1080×1920",
      bA_GroupAria: "Styles de sous-titres",
      bA_Note:
        "Chaque style est une base : animation, surlignage, position, teinte d’accent, taille et nombre de mots par ligne se surchargent par clip.",
      presetReplay: "Rejouer les sous-titres",
      bB_Eyebrow: "Score calculé côté serveur",
      bB_Title: "Le modèle propose. Le code note.",
      bB_Body:
        "Chaque critère est noté de 0 à 10 par le modèle, puis pondéré ici — jamais par le modèle.",
      bB_ScoreAria: "Exemple de score : 84 sur 100",
      bB_ScoreMetaHtml: "Exemple · moment 01<br />score / 100",
      critControversy: "Potentiel de controverse",
      critEmotion: "Intensité émotionnelle",
      critReaction: "Potentiel de réaction",
      critOriginality: "Originalité / surprise",
      critStandalone: "Valeur autonome",
      critInformative: "Valeur informative",
      bC_Eyebrow: "Garde-fou",
      bC_Title: "Si ce n’est pas dans la transcription, ça n’existe pas.",
      bC_Body:
        "Chaque citation renvoyée par le modèle est retrouvée mot pour mot. Un échec est rejeté ; les timecodes ne viennent jamais du modèle.",
      bC_OkQuote:
        "« Les gens pensent qu’il faut un diplôme pour réussir dans le commerce. »",
      bC_OkNote: "mot pour mot — trouvé à 01:12:40",
      bC_BadQuote: "« Les diplômes ne servent à rien. »",
      bC_BadNote: "rejetée — introuvable dans le bloc",
      bD_Eyebrow: "Recadrage 9:16",
      bD_Title: "Les visages restent dans le cadre — ou rien n’est recadré.",
      bD_Body:
        "OpenCV échantillonne des images, lisse la trajectoire et suit le visage dominant. Sous 40 % de détections cohérentes, l’image entière reste sur un fond flou.",
      bD_Face: "visage 0.91",
      bD_NoteHtml: "médiane lissée<br />recadrage auto",
      bE_Eyebrow: "Corrections au mot",
      bE_Title: "Corrigez une ligne sans retranscrire.",
      bE_Body:
        "Réécrivez les sous-titres ligne par ligne dans l’éditeur. Les corrections sont stockées au niveau du mot et réappliquées au rendu suivant, quel que soit le nombre de mots par ligne.",
      bE_LineLabel: "Ligne 02",
      bE_Mode: "mode édition",
      bE_LineHtml:
        'diplôme pour <span class="edit-word is-fixed">réussir</span> dans le commerce',
      bE_Saved: "enregistré au mot · survit à 2 → 5 mots/ligne",
      bF_Eyebrow: "Publication",
      bF_Title: "À l’heure, sur les deux plateformes.",
      bF_Body:
        "Envoyez un clip rendu vers YouTube ou TikTok sans quitter l’éditeur.",
      bF_YtNote:
        "publishAt natif — envoyée en privé, publique à l’heure dite même si Pehi-Clip est éteint.",
      bF_YtPill: "Programmation native",
      bF_TtNote:
        "Publication directe, ou envoi du MP4 dans votre boîte TikTok pour finir sur téléphone.",
      bF_TtPill: "Direct ou brouillon",
      bF_Foot:
        "Quota YouTube par défaut ≈ 6 envois/jour. Les envois TikTok programmés tournent sur le worker local.",
      bG_Eyebrow: "Mesuré sur un M1 · 8 cœurs · 16 Go",
      bG_Title: "Une vitesse de portable, pas de slides.",
      bG_Stat1Label: "Transcription temps réel",
      bG_Stat1Sub: "Whisper small int8 · 53 s d’audio en 11,1 s",
      bG_Stat2Label: "Rendu d’un clip de 28 s",
      bG_Stat2Sub: "1080×1920, fond flou, une passe",
      bG_Stat3Label: "Pour un live de 4 h",
      bG_Stat3Sub:
        "transcription sur cette machine ; l’analyse prend quelques minutes",
      bG_Note: "Un live de 4 heures est un travail par lots, pas un prompt unique.",

      ifaceMarkerLabel: "04 · L’interface",
      ifaceTitleHtml: "Entrez dans la <em>salle de montage.</em>",
      ifaceBody:
        "Tableau de bord, passages détectés, éditeur de clip. React 19 devant, FastAPI et SQLite derrière — un seul processus sur 127.0.0.1:8720.",
      shot1Alt:
        "Tableau de bord Pehi-Clip avec statistiques, projets récents et état de traitement.",
      shot1Title: "Tableau de bord",
      shot1Desc: "Stats, projets récents, état de traitement.",
      shot2Alt:
        "Vue projet avec les passages détectés, leur score, catégorie, citation et justification.",
      shot2Title: "Passages détectés",
      shot2Desc: "Score, catégorie, citation et justification ; filtrer et choisir.",
      shot3Alt:
        "Éditeur de clip avec aperçu 9:16, styles de sous-titres, points de coupe et panneau de rendu.",
      shot3Title: "L’éditeur de clip",
      shot3Desc:
        "Points de coupe, format, cadrage, sous-titres, aperçu, rendu, publication.",
      ifaceNote:
        "Captures réelles de Pehi-Clip v0.1 — en français ; toute l’interface bascule EN / FR.",

      startMarkerLabel: "05 · Lancer en local",
      startTitleHtml: "D’un live au clip en <em>cinq</em> commandes.",
      startBody:
        "Prérequis : Python 3.12+, uv, ffmpeg 7 avec libass, Node 20+, et environ 2 Go de libre pour le modèle Whisper et node_modules.",
      startTabsAria: "Façons de lancer Pehi-Clip",
      startTab1: "Depuis les sources",
      startTab2: "Docker",
      startTab3: "Wheel",
      startTab4: "CLI",
      codeBar1: "shell · sources",
      codeBar2: "shell · docker",
      codeBar3: "shell · wheel",
      codeBar4: "shell · cli",
      startNoteSource:
        "Pour le développement, cd web && npm run dev sert l’interface sur :5173 et redirige /api.",
      startNoteDocker:
        "Médias, SQLite et modèle Whisper restent dans le volume /data. L’image embarque ffmpeg avec libass et les polices Liberation/DejaVu.",
      startNoteWheel:
        "La wheel embarque l’interface compilée — pas besoin de Node sur la machine cible.",
      startNoteCli:
        "Même pipeline, sans navigateur. PEHI_LANG=fr ou --lang en change la sortie.",
      fact1Title: "Aucun compte, aucune télémétrie",
      fact1Body:
        "SQLite, médias et caches restent dans data/ sur votre machine. Rien n’est envoyé nulle part sauf si vous configurez un fournisseur d’IA.",
      fact2Title: "Pas de clé IA ? Lancez le mode mock.",
      fact2Body:
        "uv run pehi analyze video.mp4 --mock déroule tout le pipeline avec des heuristiques locales — déterministe et gratuit.",
      fact3Title: "N’importe quel fournisseur, changé à chaud",
      fact3Body:
        "OpenCode Go, DeepSeek, tout point d’accès compatible OpenAI, ou le mode hors ligne. Modifiable dans Réglages → Intelligence sans redémarrer.",
      fact4Title: "Vraiment sous licence MIT",
      fact4Body:
        "Usage commercial, modification, auto-hébergement. Gardez la mention de copyright ; les pull requests sont bienvenues.",
      startGithub: "Voir sur GitHub",
      startReadme: "Lire le README",
      startReq: "Python 3.12+ · uv · ffmpeg 7 avec libass · Node 20+ · ~2 Go libres",
      copyLabel: "Copier",
      copiedLabel: "Copié",
      copyFailedLabel: "Sélectionner et copier",
      copyAria: "Copier les commandes",
      copiedAnnounce: "Commandes copiées dans le presse-papiers.",
      copyFailedAnnounce:
        "Copie automatique impossible. Sélectionnez les commandes et copiez-les.",

      faqMarkerLabel: "06 · Questions",
      faqTitleHtml: "Les réponses, <em>sans détour.</em>",
      faqBody:
        "Y compris les vraies limites. Si quelque chose reste flou, le tracker d’issues est l’endroit prévu.",
      faqStill: "Ouvrir une issue sur GitHub",
      q1: "Pehi-Clip est-il vraiment gratuit et open source ?",
      a1: "Oui. Licence MIT : usage commercial, modification et auto-hébergement autorisés. Seule condition : conserver la mention de copyright et de permission dans les copies ou parties substantielles du logiciel.",
      q2: "Ma vidéo quitte-t-elle ma machine ?",
      a2: "Les médias restent en local et Whisper tourne en local. Quand l’analyse IA est activée, des blocs de transcription sont envoyés au fournisseur configuré (OpenCode Go, DeepSeek ou tout point d’accès compatible OpenAI). Utilisez --mock ou le mode hors ligne pour zéro appel externe.",
      q3: "Faut-il une clé IA pour essayer ?",
      a3: "Non. --mock lance une heuristique locale déterministe : tout le pipeline fonctionne sans clé. La vraie analyse choisit de meilleurs moments ; configurez-la dans .env ou dans Réglages → Intelligence, où vous pouvez tester la connexion et charger les modèles.",
      q4: "Pourquoi un moment trop long est-il abandonné au lieu d’être raccourci ?",
      a4: "Parce qu’une histoire tronquée vaut moins que pas d’histoire. La cible est 90 s et la tolérance API/rendu 95 s ; au-delà, le moment est abandonné. Augmentez CLIP_MAX_S ou raccourcissez-le à la main dans l’éditeur. Le minimum de 12 s s’atteint en ajoutant des phrases entières, jamais en coupant une phrase.",
      q5: "Où sont stockées mes clés API ?",
      a5: "Dans votre base locale (data/pehi.sqlite) ou .env, jamais dans le cloud. L’API ne renvoie qu’un suffixe masqué. Ne partagez pas ce fichier SQLite s’il contient des clés : comme un .env local, elles y sont en clair.",
      q6: "Ça marche sans GPU ?",
      a6: "Oui. Whisper tourne sur CPU en int8 par défaut ; WHISPER_DEVICE=mps est disponible sur Apple silicon et environ 2× plus rapide. Le rendu utilise ffmpeg ; la détection de visage utilise OpenCV sur CPU.",
      q7: "Combien de clips puis-je publier par jour ?",
      a7: "Sur YouTube, le quota API par défaut autorise environ six envois par jour (1 600 unités chacun sur 10 000). La programmation TikTok est gérée par le worker local : Pehi-Clip doit tourner à ce moment-là ; une app TikTok non auditée ne peut publier directement qu’en privé — utilisez le mode brouillon pour finir depuis l’application.",
      q8: "Quelles langues parle-t-il ?",
      a8: "L’interface, les messages API et la CLI sont en anglais et en français. La transcription gère les langues prises en charge par Whisper ; réglez LANGUAGE (vide = détection automatique). Les titres et descriptions IA suivent la langue de la transcription.",

      ctaEyebrow: "Open source · MIT · aucune télémétrie",
      ctaTitleHtml:
        '<span class="h1-line">Arrêtez de couper au hasard.</span><span class="h1-line"><em>Trouvez le moment.</em></span>',
      ctaBody:
        "Clonez-le, lancez-le sur votre machine et passez-lui un live de quatre heures. Si une coupe tombe mal, ouvrez une issue.",
      ctaPrimary: "Récupérer Pehi-Clip sur GitHub",
      ctaSecondary: "Retour au démarrage",
      footTagline:
        "Studio de clips open source et local-first. Lit le flux, garde l’histoire.",
      footProject: "Projet",
      footReadme: "README",
      footLicense: "Licence MIT",
      footIssues: "Issues",
      footProduct: "Produit",
      footState: "État",
      footVersion: "Version 0.1.0",
      footLocal: "Tourne sur 127.0.0.1",
      footNoTelemetry: "Aucune télémétrie",
      footBilingual: "EN / FR",
      footCopy: "Licence MIT · © 2026 contributeurs Pehi-Clip"
    }
  };

  var META = {
    en: {
      title: "Pehi-Clip — the edit that understands",
      description:
        "Open source (MIT). Pehi-Clip reads long streams, anchors cuts to the sentence, verifies every quote, and renders vertical subtitled clips."
    },
    fr: {
      title: "Pehi-Clip — le montage qui comprend",
      description:
        "Open source (MIT). Pehi-Clip lit de longs lives, cale les coupes sur la phrase, vérifie chaque citation et rend des clips verticaux sous-titrés."
    }
  };

  /* ------------------------------------------------------------------ */
  /* Données des moments (démo de l'interface)                           */
  /* ------------------------------------------------------------------ */
  var MOMENTS = [
    {
      tagClass: "tag-coral",
      score: 84,
      time: "01:12:40",
      duration: "38 s",
      en: {
        cat: "Controversy",
        title: "The degree doesn’t make the dealer",
        before: "…and that’s what I keep telling them:",
        quote:
          "People think you need a degree to succeed in business. That’s false. I’ve seen dealers make millions without ever setting foot in a classroom.",
        after: "…and that changed everything for me.",
        why: "A blunt claim that pits school against street smarts — built for the comments.",
        hook: "The degree doesn’t make the dealer",
        caption:
          "THAT’S FALSE. DEALERS MAKE MILLIONS WITHOUT A CLASSROOM."
      },
      fr: {
        cat: "Controverse",
        title: "Le diplôme ne fait pas le négociant",
        before: "…et c’est ce que je leur répète :",
        quote:
          "Les gens pensent qu’il faut absolument un diplôme pour réussir dans le commerce. C’est faux. J’ai vu des négociants faire des millions sans jamais mettre les pieds dans une salle de classe.",
        after: "…et ça a tout changé pour moi.",
        why: "Une affirmation tranchée qui oppose diplôme et réussite, terrain propice aux débats en commentaires.",
        hook: "Le diplôme ne fait pas le négociant",
        caption:
          "C’EST FAUX. DES NÉGOCIANTS FONT DES MILLIONS SANS SALLE DE CLASSE."
      }
    },
    {
      tagClass: "tag-amber",
      score: 78,
      time: "02:48:05",
      duration: "28 s",
      en: {
        cat: "Emotion",
        title: "Fear is not a reason to stand still",
        before: "…so I told myself something simple:",
        quote:
          "I was afraid, but fear is not a reason to stay still all your life.",
        after: "…and that’s when I started.",
        why: "A sincere note on the fear of change that resonates with many viewers.",
        hook: "Fear is not a reason to stand still",
        caption: "FEAR IS NOT A REASON TO STAY STILL."
      },
      fr: {
        cat: "Émotion",
        title: "La peur n’est pas une raison d’immobilisme",
        before: "…alors je me suis dit une chose simple :",
        quote:
          "J’avais peur, mais la peur n’est pas une raison pour rester immobile toute sa vie.",
        after: "…et c’est là que j’ai commencé.",
        why: "Une note d’émotion sincère sur la peur du changement, qui résonne chez beaucoup de spectateurs.",
        hook: "La peur n’est pas une raison d’immobilisme",
        caption: "LA PEUR N’EST PAS UNE RAISON DE RESTER IMMOBILE."
      }
    },
    {
      tagClass: "tag-mint",
      score: 71,
      time: "00:24:18",
      duration: "46 s",
      en: {
        cat: "Insight",
        title: "Why a 4-hour stream never goes in one prompt",
        before: "Someone asked how the analysis works:",
        quote:
          "A four-hour stream never goes in a single call. We cut it into blocks, understand each block, then compare.",
        after: "That’s where the good moments come from.",
        why: "Explains the method behind the tool — for creators who want to see how the selection works.",
        hook: "Four hours never go in one prompt",
        caption: "CUT IT INTO BLOCKS. UNDERSTAND. THEN COMPARE."
      },
      fr: {
        cat: "Analyse",
        title: "Pourquoi un live de 4 h ne part pas en un seul prompt",
        before: "On m’a demandé comment marche l’analyse :",
        quote:
          "Un live de quatre heures ne part jamais dans un seul appel. On le découpe en blocs, on comprend chaque bloc, puis on compare.",
        after: "C’est là que sortent les bons moments.",
        why: "Le passage explique la méthode derrière l’outil — utile pour les créateurs qui veulent comprendre le tri.",
        hook: "Quatre heures ne partent pas en un prompt",
        caption: "ON LE DÉCOUPE EN BLOCS. ON COMPREND. PUIS ON COMPARE."
      }
    }
  ];

  var PRESETS = ["impact", "clean", "punch", "hormozi", "karaoke", "neon", "bounce", "cinema", "vivid"];
  var PRESET_DESC = {
    en: {
      impact: "Uppercase, amber active word, pop.",
      clean: "Lowercase, seafoam green, subtle zoom.",
      punch: "Two words per line, coral red, shake.",
      hormozi: "Thick halo, lemon yellow, black outlines.",
      karaoke: "Native word-by-word fill.",
      neon: "Cyan halo and glowing zoom.",
      bounce: "Squash and release on every word.",
      cinema: "Sober, underlined, five words per line.",
      vivid: "Alternating colours on every word."
    },
    fr: {
      impact: "Majuscules, mot actif ambre, pop.",
      clean: "Minuscules, vert d’eau, zoom discret.",
      punch: "Deux mots par ligne, rouge corail, secousse.",
      hormozi: "Halo épais, jaune citron, contours noirs.",
      karaoke: "Remplissage mot à mot natif.",
      neon: "Halo cyan et zoom lumineux.",
      bounce: "Écrasement et rebond à chaque mot.",
      cinema: "Sobre, souligné, cinq mots par ligne.",
      vivid: "Couleurs alternées à chaque mot."
    }
  };
  var SAMPLE_WORDS = {
    en: ["THIS", "IS", "WHERE", "IT", "CLICKS"],
    fr: ["C’EST", "ICI", "QUE", "TOUT", "BASCULE"]
  };

  /* ------------------------------------------------------------------ */
  /* État & helpers                                                      */
  /* ------------------------------------------------------------------ */
  function initialLang() {
    try {
      var saved = localStorage.getItem("pehi-landing-lang");
      if (saved === "en" || saved === "fr") return saved;
    } catch (e) {}
    var nav = (navigator.languages && navigator.languages[0]) || navigator.language || "en";
    return String(nav).toLowerCase().indexOf("fr") === 0 ? "fr" : "en";
  }

  var lang = initialLang();
  var currentMoment = 0;
  var currentPreset = "impact";
  var captionTimers = [];
  var presetTimers = [];

  function $(sel, ctx) {
    return (ctx || document).querySelector(sel);
  }
  function $all(sel, ctx) {
    return Array.prototype.slice.call((ctx || document).querySelectorAll(sel));
  }
  function setText(id, value) {
    var el = document.getElementById(id);
    if (el) el.textContent = value;
  }
  function splitWords(text) {
    return String(text)
      .trim()
      .split(/\s+/)
      .filter(Boolean);
  }
  function buildCaption(el, text) {
    el.textContent = "";
    splitWords(text).forEach(function (w) {
      var span = document.createElement("span");
      span.className = "cw";
      span.textContent = w;
      el.appendChild(span);
    });
  }
  function clearTimers(list) {
    list.forEach(function (t) {
      clearTimeout(t);
    });
    list.length = 0;
  }
  function rememberTimer(list, fn, delay) {
    list.push(setTimeout(fn, delay));
  }

  /* ------------------------------------------------------------------ */
  /* Hero — cut room                                                     */
  /* ------------------------------------------------------------------ */
  function renderMoment(index, opts) {
    opts = opts || {};
    var m = MOMENTS[index];
    if (!m) return;
    currentMoment = index;
    var loc = m[lang];
    var d = DICT[lang];

    $all("[data-moment-btn]").forEach(function (btn, i) {
      var on = i === index;
      btn.setAttribute("aria-pressed", on ? "true" : "false");
      var catEl = $(".mt-cat", btn);
      if (catEl) catEl.textContent = MOMENTS[i][lang].cat;
    });
    $all("[data-wave-band]").forEach(function (band, i) {
      band.classList.toggle("is-active", i === index);
    });

    var tag = document.getElementById("moment-tag");
    if (tag) {
      tag.className = "tag " + m.tagClass;
      tag.textContent = loc.cat;
    }
    setText("moment-time", m.time + " · " + m.duration);
    setText("moment-title", loc.title);
    setText("moment-before", loc.before);
    setText("moment-quote", loc.quote);
    setText("moment-after", loc.after);
    setText("moment-why", loc.why);
    setText("moment-score-num", String(m.score));
    var ring = document.getElementById("moment-ring");
    if (ring) {
      var circumference = 113.1;
      ring.style.strokeDashoffset = (circumference * (1 - m.score / 100)).toFixed(2);
    }
    var scoreWrap = document.getElementById("moment-score");
    if (scoreWrap) {
      scoreWrap.setAttribute(
        "aria-label",
        lang === "fr"
          ? "Score " + m.score + " sur 100"
          : "Score " + m.score + " out of 100"
      );
    }

    setText("clip-hook", loc.hook);
    setText("clip-meta", "9:16 · " + m.duration);
    var captionEl = document.getElementById("clip-caption");
    if (captionEl) buildCaption(captionEl, loc.caption);

    if (opts.animate) {
      playCaption();
    } else {
      showCaptionFinal();
    }

    if (opts.announce) {
      setText(
        "cutroom-status",
        lang === "fr"
          ? "Moment " + (index + 1) + " affiché : " + loc.title
          : "Showing moment " + (index + 1) + ": " + loc.title
      );
    }
    var replay = document.getElementById("clip-replay");
    if (replay) {
      replay.setAttribute("aria-label", d.crReplay);
      replay.title = d.crReplay;
    }
  }

  function showCaptionFinal() {
    clearTimers(captionTimers);
    var captionEl = document.getElementById("clip-caption");
    if (!captionEl) return;
    var words = $all(".cw", captionEl);
    words.forEach(function (w, i) {
      w.classList.toggle("is-active", i === words.length - 1);
    });
    var bar = document.getElementById("clip-progress-bar");
    if (bar) bar.style.transform = "scaleX(0.62)";
  }

  function playCaption() {
    clearTimers(captionTimers);
    var captionEl = document.getElementById("clip-caption");
    if (!captionEl) return;
    var words = $all(".cw", captionEl);
    if (!words.length) return;
    var bar = document.getElementById("clip-progress-bar");
    if (reduceMotion.matches) {
      words.forEach(function (w, i) {
        w.classList.toggle("is-active", i === words.length - 1);
      });
      if (bar) bar.style.transform = "scaleX(0.62)";
      return;
    }
    words.forEach(function (w) {
      w.classList.remove("is-active");
    });
    if (bar) {
      bar.style.transition = "none";
      bar.style.transform = "scaleX(0.04)";
      // force reflow puis rétablit la transition
      void bar.offsetWidth;
      bar.style.transition = "";
    }
    var total = 2400;
    var step = Math.max(150, Math.min(260, total / words.length));
    words.forEach(function (w, i) {
      rememberTimer(
        captionTimers,
        function () {
          words.forEach(function (x) {
            x.classList.remove("is-active");
          });
          w.classList.add("is-active");
          if (bar) {
            var p = 0.08 + 0.54 * ((i + 1) / words.length);
            bar.style.transform = "scaleX(" + p.toFixed(3) + ")";
          }
        },
        140 + i * step
      );
    });
  }

  /* ------------------------------------------------------------------ */
  /* Bento — styles de sous-titres                                       */
  /* ------------------------------------------------------------------ */
  function renderPreset(id, opts) {
    opts = opts || {};
    if (PRESETS.indexOf(id) === -1) return;
    currentPreset = id;
    var stage = document.getElementById("preset-stage");
    var desc = document.getElementById("preset-desc");
    if (stage) stage.className = "preset-stage preset preset-" + id;
    if (desc) desc.textContent = PRESET_DESC[lang][id];
    $all("[data-preset]").forEach(function (btn) {
      btn.setAttribute("aria-pressed", btn.getAttribute("data-preset") === id ? "true" : "false");
    });
    var captionEl = document.getElementById("preset-caption");
    if (captionEl) buildCaption(captionEl, SAMPLE_WORDS[lang].join(" "));
    if (opts.animate) {
      playPresetSequence();
    } else {
      showPresetFinal();
    }
  }

  function showPresetFinal() {
    clearTimers(presetTimers);
    var captionEl = document.getElementById("preset-caption");
    if (!captionEl) return;
    var words = $all(".cw", captionEl);
    words.forEach(function (w, i) {
      w.classList.toggle("is-active", i === words.length - 1);
    });
  }

  function playPresetSequence() {
    clearTimers(presetTimers);
    var captionEl = document.getElementById("preset-caption");
    if (!captionEl) return;
    var words = $all(".cw", captionEl);
    if (!words.length) return;
    if (reduceMotion.matches) {
      showPresetFinal();
      return;
    }
    words.forEach(function (w) {
      w.classList.remove("is-active");
    });
    var step = 280;
    words.forEach(function (w, i) {
      rememberTimer(
        presetTimers,
        function () {
          words.forEach(function (x) {
            x.classList.remove("is-active");
          });
          w.classList.add("is-active");
        },
        180 + i * step
      );
    });
  }

  /* ------------------------------------------------------------------ */
  /* Ticker                                                              */
  /* ------------------------------------------------------------------ */
  var ticker = document.getElementById("ticker");
  var tickerToggle = document.getElementById("ticker-toggle");

  function setTickerState(paused) {
    if (!ticker || !tickerToggle) return;
    ticker.classList.toggle("is-paused", paused);
    tickerToggle.setAttribute("aria-pressed", paused ? "true" : "false");
    var d = DICT[lang];
    var label = paused ? d.tickerPlay : d.tickerPause;
    tickerToggle.setAttribute("aria-label", label);
    tickerToggle.title = label;
  }

  if (tickerToggle) {
    tickerToggle.addEventListener("click", function () {
      var paused = ticker.classList.contains("is-paused");
      setTickerState(!paused);
    });
  }

  /* ------------------------------------------------------------------ */
  /* Copie dans le presse-papiers                                        */
  /* ------------------------------------------------------------------ */
  var copyStatus = document.getElementById("copy-status");
  var copyTimers = new Map();

  function fallbackCopy(text) {
    try {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.top = "-1000px";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      var ok = document.execCommand("copy");
      document.body.removeChild(ta);
      return ok;
    } catch (e) {
      return false;
    }
  }

  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text).then(
        function () {
          return true;
        },
        function () {
          return fallbackCopy(text);
        }
      );
    }
    return Promise.resolve(fallbackCopy(text));
  }

  function copyAriaKey(btn) {
    return btn.getAttribute("data-copy-aria") || "copyAria";
  }

  function resetCopyButton(btn) {
    btn.classList.remove("is-copied");
    var d = DICT[lang];
    var label = $(".copy-label", btn);
    if (label) label.textContent = d.copyLabel;
    btn.setAttribute("aria-label", d[copyAriaKey(btn)] || d.copyAria);
    btn.title = d[copyAriaKey(btn)] || d.copyAria;
  }

  function resetCopyButtons() {
    $all("[data-copy-target]").forEach(resetCopyButton);
    if (copyStatus) copyStatus.textContent = "";
  }

  $all("[data-copy-target]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var target = document.getElementById(btn.getAttribute("data-copy-target"));
      if (!target) return;
      var text = target.textContent;
      var d = DICT[lang];
      copyText(text).then(function (ok) {
        clearTimeout(copyTimers.get(btn));
        btn.classList.toggle("is-copied", ok);
        var label = $(".copy-label", btn);
        if (label) label.textContent = ok ? d.copiedLabel : d.copyFailedLabel;
        btn.setAttribute("aria-label", ok ? d.copiedLabel : d.copyFailedLabel);
        btn.title = ok ? d.copiedLabel : d.copyFailedLabel;
        if (copyStatus) {
          copyStatus.textContent = ok ? d.copiedAnnounce : d.copyFailedAnnounce;
        }
        copyTimers.set(
          btn,
          setTimeout(function () {
            resetCopyButton(btn);
            if (copyStatus) copyStatus.textContent = "";
          }, 2000)
        );
      });
    });
  });

  /* ------------------------------------------------------------------ */
  /* Onglets accessibles (pipeline + démarrage)                          */
  /* ------------------------------------------------------------------ */
  function initTabs(container) {
    var tablist = $('[role="tablist"]', container);
    if (!tablist) return;
    var tabs = $all('[role="tab"]', tablist);
    if (!tabs.length) return;
    var panels = tabs.map(function (tab) {
      return document.getElementById(tab.getAttribute("aria-controls"));
    });

    function select(index, focus) {
      tabs.forEach(function (tab, i) {
        var on = i === index;
        tab.setAttribute("aria-selected", on ? "true" : "false");
        tab.tabIndex = on ? 0 : -1;
        var panel = panels[i];
        if (panel) {
          if (on) {
            panel.hidden = false;
            panel.removeAttribute("data-inactive");
          } else {
            panel.hidden = true;
            panel.setAttribute("data-inactive", "");
          }
        }
      });
      if (focus && tabs[index]) tabs[index].focus();
    }

    tabs.forEach(function (tab, i) {
      tab.addEventListener("click", function () {
        select(i, false);
      });
      tab.addEventListener("keydown", function (e) {
        var next = null;
        if (e.key === "ArrowRight" || e.key === "ArrowDown") next = (i + 1) % tabs.length;
        else if (e.key === "ArrowLeft" || e.key === "ArrowUp") next = (i - 1 + tabs.length) % tabs.length;
        else if (e.key === "Home") next = 0;
        else if (e.key === "End") next = tabs.length - 1;
        if (next !== null) {
          e.preventDefault();
          select(next, true);
        }
      });
    });

    var initial = 0;
    tabs.forEach(function (tab, i) {
      if (tab.getAttribute("aria-selected") === "true") initial = i;
    });
    select(initial, false);
  }

  $all("[data-tabs]").forEach(initTabs);

  /* ------------------------------------------------------------------ */
  /* Menu mobile                                                         */
  /* ------------------------------------------------------------------ */
  var mobileNav = $(".mobile-nav");
  if (mobileNav) {
    var summary = $("summary", mobileNav);
    $all("a", mobileNav).forEach(function (link) {
      link.addEventListener("click", function () {
        mobileNav.open = false;
      });
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && mobileNav.open) {
        mobileNav.open = false;
        if (summary) summary.focus();
      }
    });
    document.addEventListener("click", function (e) {
      if (mobileNav.open && !mobileNav.contains(e.target)) mobileNav.open = false;
    });
  }

  /* ------------------------------------------------------------------ */
  /* Langue                                                              */
  /* ------------------------------------------------------------------ */
  function setMetaContent(selector, value) {
    var el = document.querySelector(selector);
    if (el) el.setAttribute("content", value);
  }

  function applyLang(next, opts) {
    opts = opts || {};
    if (next !== "en" && next !== "fr") next = "en";
    lang = next;
    root.lang = lang;
    root.setAttribute("data-lang", lang);
    var d = DICT[lang];

    $all("[data-i18n]").forEach(function (el) {
      var key = el.getAttribute("data-i18n");
      if (d[key] != null) el.textContent = d[key];
    });
    $all("[data-i18n-html]").forEach(function (el) {
      var key = el.getAttribute("data-i18n-html");
      if (d[key] != null) el.innerHTML = d[key];
    });
    $all("[data-i18n-aria]").forEach(function (el) {
      var key = el.getAttribute("data-i18n-aria");
      if (d[key] != null) el.setAttribute("aria-label", d[key]);
    });
    $all("[data-i18n-alt]").forEach(function (el) {
      var key = el.getAttribute("data-i18n-alt");
      if (d[key] != null) el.setAttribute("alt", d[key]);
    });
    $all("[data-i18n-title]").forEach(function (el) {
      var key = el.getAttribute("data-i18n-title");
      if (d[key] != null) el.setAttribute("title", d[key]);
    });

    $all("[data-lang-btn]").forEach(function (btn) {
      btn.setAttribute("aria-pressed", btn.getAttribute("data-lang-btn") === lang ? "true" : "false");
    });

    document.title = META[lang].title;
    setMetaContent('meta[name="description"]', META[lang].description);
    setMetaContent('meta[property="og:title"]', META[lang].title);
    setMetaContent('meta[property="og:description"]', META[lang].description);
    setMetaContent('meta[name="twitter:title"]', META[lang].title);
    setMetaContent('meta[name="twitter:description"]', META[lang].description);
    setMetaContent('meta[property="og:locale"]', lang === "fr" ? "fr_FR" : "en_US");

    renderMoment(currentMoment, { animate: false, announce: false });
    renderPreset(currentPreset, { animate: false });
    setTickerState(ticker ? ticker.classList.contains("is-paused") : false);
    resetCopyButtons();

    var presetReplay = document.getElementById("preset-replay");
    if (presetReplay) {
      presetReplay.setAttribute("aria-label", d.presetReplay);
      presetReplay.title = d.presetReplay;
    }

    if (opts.persist) {
      try {
        localStorage.setItem("pehi-landing-lang", lang);
      } catch (e) {}
    }
  }

  $all("[data-lang-btn]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      applyLang(btn.getAttribute("data-lang-btn"), { persist: true });
      playCaption();
    });
  });

  /* ------------------------------------------------------------------ */
  /* Interactions du hero et des presets                                 */
  /* ------------------------------------------------------------------ */
  $all("[data-moment-btn]").forEach(function (btn, i) {
    btn.addEventListener("click", function () {
      renderMoment(i, { animate: true, announce: true });
    });
    btn.addEventListener("keydown", function (e) {
      if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
      e.preventDefault();
      var next = (i + (e.key === "ArrowRight" ? 1 : -1) + MOMENTS.length) % MOMENTS.length;
      var target = $('[data-moment-btn="' + next + '"]');
      if (target) target.focus();
      renderMoment(next, { animate: true, announce: true });
    });
  });

  var clipReplay = document.getElementById("clip-replay");
  if (clipReplay) {
    clipReplay.addEventListener("click", function () {
      playCaption();
    });
  }

  $all("[data-preset]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      renderPreset(btn.getAttribute("data-preset"), { animate: true });
    });
  });

  var presetReplay = document.getElementById("preset-replay");
  if (presetReplay) {
    presetReplay.addEventListener("click", function () {
      playPresetSequence();
    });
  }

  /* ------------------------------------------------------------------ */
  /* Révélations, progression, header                                    */
  /* ------------------------------------------------------------------ */
  var revealEls = $all("[data-reveal]");
  if ("IntersectionObserver" in window && !reduceMotion.matches) {
    var revealIo = new IntersectionObserver(
      function (entries) {
        entries.forEach(function (entry) {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-in");
            revealIo.unobserve(entry.target);
          }
        });
      },
      { rootMargin: "0px 0px -6% 0px", threshold: 0.08 }
    );
    revealEls.forEach(function (el) {
      revealIo.observe(el);
    });
  } else {
    revealEls.forEach(function (el) {
      el.classList.add("is-in");
    });
  }

  var presetStage = document.getElementById("preset-stage");
  var presetPlayed = false;
  if (presetStage) {
    if ("IntersectionObserver" in window && !reduceMotion.matches) {
      var presetIo = new IntersectionObserver(
        function (entries) {
          if (!presetPlayed && entries.some(function (e) { return e.isIntersecting; })) {
            presetPlayed = true;
            playPresetSequence();
            presetIo.disconnect();
          }
        },
        { threshold: 0.3 }
      );
      presetIo.observe(presetStage);
    } else {
      showPresetFinal();
    }
  }

  var header = document.getElementById("site-header");
  var progress = document.getElementById("scroll-progress");
  var rafPending = false;

  function updateScroll() {
    rafPending = false;
    var y = window.scrollY || window.pageYOffset || 0;
    if (header) header.classList.toggle("is-scrolled", y > 8);
    if (progress) {
      var max = document.documentElement.scrollHeight - window.innerHeight;
      var p = max > 0 ? Math.min(1, Math.max(0, y / max)) : 0;
      progress.style.transform = "scaleX(" + p.toFixed(4) + ")";
    }
  }
  function onScroll() {
    if (rafPending) return;
    rafPending = true;
    window.requestAnimationFrame(updateScroll);
  }
  window.addEventListener("scroll", onScroll, { passive: true });
  window.addEventListener("resize", onScroll);

  if (reduceMotion.addEventListener) {
    reduceMotion.addEventListener("change", function () {
      renderMoment(currentMoment, { animate: false, announce: false });
      renderPreset(currentPreset, { animate: false });
      revealEls.forEach(function (el) {
        el.classList.add("is-in");
      });
    });
  }

  /* ------------------------------------------------------------------ */
  /* Init                                                                */
  /* ------------------------------------------------------------------ */
  applyLang(lang, { persist: false });
  setTickerState(false);
  updateScroll();
  playCaption();
  if (presetStage && reduceMotion.matches) showPresetFinal();
})();
