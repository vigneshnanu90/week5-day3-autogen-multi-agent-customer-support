# Support HQ — 3D office frontend

The frontend for the multi-agent support backend in this repo. It shows a 3D office: a customer question lands at reception, the Manager reads it at his desk and emails the job to the right specialists (urgent cases: he phones anyone away from their desk, then briefs them in person). Specialists read the email at their desk, or on their mobile if they're on a break and walk back, work on it and email the answer back, and the answer comes back into the chat. The camera cuts to whoever is on the phone, then to the answer. Between questions the office carries on: people type, chat, fetch water and go to the pantry.

Stack: [Vite](https://vite.dev) + [three.js](https://threejs.org) 0.160 (plain JavaScript, no framework). Office models and textures come from Poly Haven (CC0). The people are from Mixamo.

## Run it

```powershell
cd frontend
npm install
npm run dev          # http://localhost:3000
```

In another terminal, start the backend from the repo root:

```powershell
uvicorn app.api.main:app --reload --port 8000
```

Port 3000 is the origin the backend's CORS allows by default (`ALLOWED_ORIGINS`). In dev, Vite proxies `/api/*` to the backend (`BACKEND_URL` in `.env`), so `/api/chat` reaches `POST /chat`.

Other scripts:

```powershell
npm run build        # production build into dist/
npm run preview      # serve dist/ on :3000
```

## Layout

```
frontend/
  index.html               page markup: header stats, chat panel, 3D stage, timeline, assignments board
  vite.config.js           dev server on :3000, /api proxy to the FastAPI backend
  .env.example             BACKEND_URL, VITE_API_BASE, VITE_DEMO_CUSTOMER_ID (copy to .env)
  src/
    main.js                the 3D office: scene build, people, routing animation, chat flow
    styles/main.css        all page styles
    api/client.js          chatStream() / chat() / health() for POST /chat/stream, POST /chat, GET /health
  public/assets/           served as-is at /assets/...
    polyhaven/models/      office furniture (glTF JSON with embedded buffers + 1k jpg textures)
    polyhaven/textures/    parquet floor, plaster walls, fabric
    people/                6 Mixamo characters + manifest.json + tex/ (1024 px textures)
    anims/                 Mixamo animations listed in people/manifest.json (see "Who does what" below)
  tools/convert_mixamo.py  turns Mixamo FBX downloads into the files in public/assets/people and anims
  tools/optimize_models.mjs  simplifies the heaviest models with gltfpack (see Performance)
```

Models are stored as `.json` (glTF with embedded data) and not `.glb`, so that hosts that only serve common web file types can serve them as well.

## Connecting to the backend

On load, the page calls `GET /health`.

- **Backend running:** the chat is **live**.
  - Each question goes to `POST /chat/stream` through `src/api/client.js`. The session id is kept between turns.
  - The stream sends `routed` as soon as triage decides, so the manager starts phoning desks within a few seconds instead of waiting for the whole turn. Then come `agent_start` / `agent_done` per specialist, `composing`, `handoff` when it goes to a person, and `final` with the same body `POST /chat` returns.
  - Each routed desk gets a call: the camera zooms to the manager dialling, then to the specialist whose phone rings and who picks up. The specialist works until the backend reports that agent done, then calls the manager back, and the camera goes to the manager and on to the answer in the chat.
  - If the turn is escalated, the escalation desk (or the manager) phones the human desk.
  - The `reply` shows as one card, tagged with `active_agent`. The `suggested_actions` appear as buttons, and the `handoff` ticket shows when there is one.
  - Clicking a button sends that action back to `/chat`, for example Confirm or Decline on a staged cancel.
  - The preset questions switch to ones that match the seeded customer `CUST-1001`.
- **Backend not running:** the page falls back to **demo mode**, with keyword routing and sample answers, and says so in the chat.

The backend agent ids map to desks in `BID` in `src/main.js`:

| backend id | desk |
|---|---|
| order_tracking | Tracking |
| order_delivery | Delivery |
| order_cancellation | Cancel |
| product_catalog | Catalog |
| refund_policy | Refund |
| exchange_damaged | Exchange |
| payment_billing | Payment |
| promo_loyalty | Promo |
| negative_review_escalation | Escalation |
| account_security | Security |

A live turn takes about 15–60 s, because triage, each specialist and the composer are separate model calls. The office shows progress the whole time.

`POST /chat` still works and returns the same response without the progress events.

## Performance

The page sizes itself to the machine. It reads the GPU name, and on integrated graphics (AMD Radeon Graphics, Intel UHD/Iris and similar) or ≤4 GB devices it starts in **Fast mode**:

- a lower render resolution;
- a smaller shadow map, updated every 3rd frame;
- 30 fps while nothing is moving;
- no SSAO.

On any machine:

- static furniture is merged into a few draw calls at load;
- off-screen people aren't drawn;
- resolution adapts to keep about 60 fps.

The **Fast mode** button and `?fast` / `?high` in the URL override the choice. Add `?fps` to see frame rate, resolution, draw calls and triangles.

The heaviest models were simplified with gltfpack. For example, the potted plant went from 176k to 18k triangles, and each person from about 52k to 24k. To redo it with other ratios, edit `TARGETS` in `tools/optimize_models.mjs` and run:

```powershell
node tools/optimize_models.mjs
```

It always starts from the originals kept in `assets-src/original/`.

**Auth:** the backend currently trusts an `X-Customer-Id` header (`VITE_DEMO_CUSTOMER_ID` in `.env`, default `CUST-1001`). That's a stub; replace it with a real session token before going live.

## Who does what

| Moment | Manager | Specialist |
|---|---|---|
| No work | seated at his desk, alternating `sit_idle` (Male Sitting Pose) and `sit_typing` | types at the desk (`sit_typing`), with breaks (see "Office life") |
| Question arrives | reads it at his laptop (`sit_typing`) | |
| Assigning a job | types an email at his laptop (`sit_typing`); an envelope flies to the desk | at the desk: the email opens on their monitor, filmed from the front-side of the desk. Away: their mobile buzzes, they read it (`text_stand`, Texting While Standing) and walk back still reading (`walk_text`, Walking While Texting), pocketing the phone at the desk |
| Desks working | seated | types (`sit_typing`) |
| Job done | reads the reply at his laptop | emails the answer back (envelope to the cabin) |
| **High priority** | phones agents who are away from their desk (`sit_phone`), then gets up (`sit_to_stand`), walks to each desk, briefs the agent in person (`talk`), walks back texting (`text_walk`) and sits down (`stand_to_sit`). Takes their call-back seated | away: answers on the spot (`phone`, Talking On A Cell Phone) and walks back. At the desk: swivels toward him (`sit_talk`), works, then phones him when done (`sit_phone`) |

A question is high priority when it goes to the Escalation desk, or its text says something like urgent, hacked, fraud, legal, court or ridiculous (`URGENT` in `src/main.js`). The task list marks it **Urgent**.

### Desks and typing

Mixamo's Sitting Typing expects a keyboard lower than a 75 cm desk, so the desks are 67 cm (`DESK_TOP`), and at load each character is measured playing the clip (`typingLift()`): if their fingertips would still go below the keyboard, they sit up to 7 cm higher on a raised chair. The manager gets the same treatment at his laptop. The same measurement records where each character's fingertips land while typing (`p.typeAt`), and the keyboard is put right under them, with the mouse by the right hand; the manager's laptop is placed so its keys are under his hands.

### Light and dark mode

The **Dark / Light** button in the header switches the theme and remembers it (`localStorage`). Without a saved choice the page follows the system setting. In dark mode the 3D office shows a night city outside the windows.

### Office life

Between jobs the specialists don't sit still:

- **Chai break:** two or three neighbours walk to the pantry behind the back row with their own desk mugs. Each uses the coffee machine (`give`), then they stand at the table chatting (`talk` / `idle`, small-talk bubbles) and drinking (`drink`), then walk back and sit down. Sometimes someone stretches first after getting up (`stretch`).
- **Water:** one agent fills their mug at the cooler, drinks from it twice (`drink`), and goes back.
- **Desk chat:** an agent walks over to a neighbour, waves (`wave2`), and the neighbour swivels toward them; they chat for a few seconds, and the seated one sometimes laughs (`sit_laugh`).
- **Coffee at the desk:** an agent picks up their mug and drinks without getting up (`sit_drink`).
- **Breather:** an agent leans back (`sit_idle`) for a few seconds.

The receptionist sometimes waves (`wave2`) as she passes a new question on.

At most 4 of the 10 desks are away at once. A call from the manager cuts any of this short: the agent answers where they are and walks straight back. The Desk inspector shows what each agent is doing (At desk, Chai break, Chatting with …, Heading back, Working).

People walk around furniture: desks, the cabin, the pantry and the lounge are boxes on the floor plan, and a route goes straight when the line is clear, otherwise along aisle waypoints (`OBS` / `NODES` / `route()`). If a character has no Drinking clip, a sip falls back to bending the left arm on top of whatever clip is playing (`sipSolve()`). Sitting Drinking and Sitting Laughing were recorded at another spot, height and heading, so `loadRig()` cuts Sitting Drinking to its seated part (from 4 s) and moves both clips' hips onto Sitting Pose's, so the person stays in the chair facing the desk. Waving (0.5 s) is too short to read, so Waving Gesture is used. Office life is off when "Skip animation" is on.

The walking clips (`walk`, `text_walk`, `walk_text`, `phone_pace`) are cut to a straight stretch and looped (`seamless()` spreads the small pose jump at the loop point over the whole stride, so there is no hitch each step), and the page moves the person at the speed measured from the clip, so the feet don't slide. `MOVE` in `loadRig()` says where each straight stretch starts.

### Camera on people

When the camera goes to someone away from their desk, it stays in front of them, a little to one side, and follows them as they walk back (`closePerson()`). It turns with them gently. Each position it might take is checked against the room walls and the floor plan (`camSpot()`), so it never ends up outside the office or inside furniture. At the desk, close-ups are taken from the front-side (`closeUp()`).

## Changing the people

1. Download characters and animations from mixamo.com as **FBX Binary, With Skin, 30 fps** into `assets-src/mixamo/`. Keep Mixamo's own file names; the name mapping is at the top of the script.
2. Get FBX2glTF (v0.13.1, Godot fork) into `tools/fbx2gltf/FBX2glTF-windows-x86_64/`.
3. Run `python tools/convert_mixamo.py` (needs Pillow).
   To add only some animations, map their Mixamo names in `ANIMS` at the top of the script, then:
   `python tools/convert_mixamo.py --anims "C:\path\Fist Pump.fbx" ...` (adds them to `manifest.json`).
4. Pick who plays whom in `src/main.js`: `ROLE` (manager, human desk, reception) and `AGENTS`.

`assets-src/` and `tools/fbx2gltf/` are git-ignored because they are large.
