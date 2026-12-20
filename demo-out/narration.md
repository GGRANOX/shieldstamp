# ShieldStamp demo: narration script (English)

Read this over the silent video `demo-out/shieldstamp-demo.mp4` (2:33). Times match the on-screen captions
(`captions.srt`). Each block fits its slot at a calm pace (about 140 words per minute).

To add the voice track after recording `voice.m4a`:

```bash
ffmpeg -i demo-out/shieldstamp-demo.mp4 -i voice.m4a -map 0:v -map 1:a -c:v copy -c:a aac -b:a 96k -shortest shieldstamp-demo-voice.mp4
```

| Time | Say |
|---|---|
| 0:00 – 0:07 | Hi, I'm Artyom. This is ShieldStamp: private timestamps for research on Zcash, for Category Three, Records and Verification. |
| 0:07 – 0:15 | Say I have a thesis draft, my results and my code. I want proof they existed today, without publishing them or even their hashes. |
| 0:15 – 0:21 | Every line of every file gets its own secret salt. Lines form a tree per file, and the files form one batch tree. |
| 0:21 – 0:26 | My wallet opens a fresh Orchard account just for this stamp. |
| 0:26 – 0:31 | The batch root goes into the encrypted memo of one shielded transaction, Orchard to Orchard. |
| 0:31 – 0:38 | It's mined, and I get one receipt per file. The files never leave my laptop. |
| 0:38 – 0:46 | Everyone else on the network sees no transparent parts, no amounts, no readable memo. Just two Orchard actions and a fee. |
| 0:46 – 0:50 | (fast-forward card: a few more blocks) |
| 0:50 – 0:58 | Later, I send a reviewer only the thesis draft and its receipt. |
| 0:58 – 1:03 | They check it on their own Zcash node. The transaction ID is recomputed from raw bytes with librustzcash. |
| 1:03 – 1:07 | The viewing key in the receipt opens exactly one note, and its memo commits to this file. |
| 1:07 – 1:13 | Verified: the draft existed before the Build Weekend deadline. My other files stay private. |
| 1:13 – 1:20 | And here's the highlight: I can prove one sentence and keep the rest of my thesis secret. |
| 1:20 – 1:28 | The excerpt holds just line three, the headline result, with its own salt and Merkle path. Nothing else. |
| 1:28 – 1:34 | The reviewer checks that exactly this line, at exactly this position, was in the stamped file. |
| 1:34 – 1:40 | Verified on chain. The hidden lines can't even be guessed, because each one has a secret salt. |
| 1:40 – 1:47 | Now let's cheat. I change one number in the draft… |
| 1:47 – 1:52 | …and the check fails. It no longer matches what was sealed on chain. |
| 1:52 – 1:58 | Next, a forged receipt that claims an earlier date. |
| 1:58 – 2:04 | It fails too. The block on the reviewer's own node decides the date, not the receipt. |
| 2:04 – 2:17 | This is the whole receipt: salts, a Merkle path, the transaction ID and a viewing key for one note. No spending key, nothing about the other files. |
| 2:17 – 2:24 | Thirty-seven unit tests pass, including a real regtest transaction replayed through the Zcash Rust libraries. |
| 2:24 – 2:33 | So Zcash gives us a sealed envelope and a clock at once. Everything runs on a local regtest of real zcashd nodes, with test coins only. Code is linked in this post. Thanks! |
