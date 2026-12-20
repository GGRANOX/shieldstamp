# ShieldStamp: private timestamps for research on Zcash

Prove that a file existed before a certain time **without publishing the file, its hash, or who you are**.
ShieldStamp seals a Merkle root of your files inside an **encrypted Orchard memo** of one shielded Zcash
transaction. Later you hand one reviewer one file plus its receipt, and they check it against **their own
Zcash node**. Nobody else learns that a stamp exists.

**Highlight: prove one sentence, keep the thesis secret.** Every line of every file is committed with its own
salt, so you can later disclose a single line (say, the headline result on page 4) and a reviewer can check that
exactly this line, at exactly this position, was in the document stamped in block N, while every other line stays
hidden, even from brute force.

Test funds only: regtest coins. No real money.

| | |
|---|---|
| Category | III. Records & Verification (starter ideas: research timestamping, document verification, sealed submissions) |
| Challenge | None |
| Network | Local Zcash **regtest** chain: three real `zcashd` v6.20.0 nodes, NU6.1 rules, Orchard. See [Testnet](#testnet) |
| License | MIT |
| Demo video | in the Build Weekend Telegram Submissions topic (`demo-out/shieldstamp-demo.mp4`, silent version) |
| Submitted commit | the full hash given in the submission form |

## 1. Team

- Name: Artyom (GitHub `GGRANOX`), solo
- Role: project owner. Asked for a Category III project, reviews the code and the on-chain demo, records the narration and submits. See [Existing work and AI assistance](#existing-work-and-ai-assistance).

## 2. Project Description

**Problem.** Researchers, students and competition entrants often need to show *later* that a draft, a dataset or
an answer existed *earlier*: priority on a result, a thesis draft before a plagiarism dispute, an entry before a
deadline. Public timestamping (OpenTimestamps style) writes the document hash in clear on a public chain. That
hash links the author's address to the work forever, shows when and how often they publish, and for short or
guessable documents (an answer, a bid, a result table) the hash itself can be brute-forced.

**Who it is for.** Students and researchers (thesis drafts, lab notebooks, datasets, code), competition and
hackathon organisers who want sealed submissions, anyone who needs "this existed before date X" proofs without a
trusted notary.

**How it works.**

```
 researcher laptop                       Zcash chain                     reviewer laptop
 thesis.md  results.csv  analysis.py
   | sha256 + own 32-byte salt each
   v
 salted leaves -> Merkle root R
   | one shielded Orchard tx, 0-value note to a FRESH account,
   | encrypted memo "SHIELDSTAMP1 R 3"  ------------------>  block 145 (time T)
   v
 3 receipts (one per file)                                    thesis.md + its receipt only
                                                              | own zcashd node: raw tx, block
                                                              | recompute txid (librustzcash)
                                                              | decrypt memo with receipt's UIVK
                                                              v
                                                   VERIFIED: thesis.md existed no later than T
```

1. `shieldstamp stamp FILE...` splits every file into lines (every byte belongs to a line), commits each line
   with its index and its own salt (derived from a secret per-file seed with HMAC-SHA256) into a per-file Merkle
   tree, then puts the per-file roots, each with its own random 32-byte salt, into one batch Merkle tree
   (domain-separated SHA-256).
2. The lab wallet creates a **fresh Orchard account**, sends a **0-value note** to it with memo
   `SHIELDSTAMP1 <root> <count>` using `z_sendmany` with `FullPrivacy` (Orchard to Orchard only), and waits for a block.
3. For each file it writes a receipt: file hash, line seed, file salt, Merkle path, txid, block hash, height, time
   and the **Orchard incoming viewing key (UIVK) of the fresh account**. The receipt holds no spending key.
4. `shieldstamp verify FILE RECEIPT` on the reviewer's own node checks, without trusting the receipt:
   - the file hashes to the receipt's hash, and its salted leaf plus Merkle path gives the root;
   - the transaction bytes from the reviewer's node hash to the receipt's txid (ZIP-244, computed by librustzcash);
   - that txid is in the claimed block, the block is in the best chain, with at least N confirmations, and its
     height and time match the receipt;
   - the UIVK **decrypts an Orchard note in that transaction** (orchard crate trial decryption) whose memo
     commits to exactly that root;
   - optional: block time or height is before a deadline (`--deadline 2026-12-20T18:59:00Z`, `--deadline-height`).
5. `shieldstamp excerpt FILE RECEIPT --lines 4` makes an **excerpt**: only the chosen lines, each with its own
   salt and Merkle path, plus the file salt, batch path and anchor. It contains no line seed, no file hash and no
   other line. `shieldstamp verify-excerpt EXCERPT` runs the same chain checks as above, after checking that every
   disclosed line, at its stated position, leads to one per-file root.
6. `shieldstamp inspect TXID` shows what any other node sees: no transparent inputs or outputs, no Sapling parts,
   two Orchard actions with unreadable ciphertexts, value balance = fee.

## 3. Zcash Integration

- **How it uses Zcash.** The Zcash chain is both the clock (block height and time under consensus rules) and the
  sealed envelope (Orchard note encryption). The proof is checked with Zcash's own Rust libraries.
- **Tools and libraries.**
  - `zcashd` v6.20.0 JSON-RPC: `z_getnewaccount`, `z_getaddressforaccount` (Orchard-only unified address),
    `z_exportviewingkey`, `z_sendmany` (`FullPrivacy`, encrypted 512-byte memo), `getrawtransaction`, `getblock`,
    `getblockhash`, `getblockheader`.
  - Rust core `zs-crypto/` built on **librustzcash**: `zcash_primitives` 0.32 (v5 transaction parsing, ZIP-244 txid),
    `orchard` 0.17 (`FullViewingKey -> IncomingViewingKey`, `Bundle::decrypt_outputs_with_keys`),
    `zcash_address` 0.15 (ZIP-316 unified viewing key encoding), `zcash_protocol` 0.12 (branch IDs).
  - Python 3 standard library only for the CLI and protocol logic.
- **What stays private.**
  - On chain: everything. Observers see an Orchard-only transaction with two actions and a fee. Not the memo, not
    that it is a timestamp, not the amount (0), not the sender or receiver.
  - Towards a reviewer of an excerpt: only the disclosed lines, their positions and the file's line count. The
    other lines are committed with secret salts, so even short or guessable lines cannot be brute-forced.
  - Towards a reviewer: only the file you give them. Other files in the same batch stay hidden because every leaf
    has its own random salt; the reviewer sees two random-looking sibling hashes and the batch size.
  - The funding wallet is never linked: the reviewer's key belongs to a fresh account that only ever received the
    stamp note. Change goes back to the funding account and does not decrypt with the disclosed key
    (`test_disclosed_key_opens_exactly_the_stamp_note`).
- **Who can access what.**
  | Party | Sees |
  |---|---|
  | Chain observer / any node | that some Orchard transaction happened, its size and fee |
  | Reviewer with one receipt | that file, its hash and salts, the batch root and size, txid, block, the stamp note's memo |
  | Reviewer with one excerpt | the disclosed lines and their positions, the line count, the batch root and size, txid, block, the memo |
  | Lab wallet owner | everything (keeps the spending keys, never shared) |

## 4. Installation

- **Prerequisites:** Linux or macOS, Docker (for `zcashd`), Python 3.10+, Rust stable (tested 1.97) with `cargo`.
- **Dependencies:** Docker image `electriccoinco/zcashd:v6.20.0`; Rust crates pinned in `zs-crypto/Cargo.lock`;
  no Python packages.
- **Steps:**

```bash
git clone https://github.com/GGRANOX/shieldstamp && cd shieldstamp
(cd zs-crypto && cargo build --release)          # builds zs-crypto/target/release/zs-crypto (~1 min)
bash scripts/regtest_up.sh                       # three zcashd nodes, funds the lab wallet (~30 s)
```

## 5. Running the Project

- **Configuration:** `--rpc URL` or `SS_RPC_URL`, `SS_RPC_USER`, `SS_RPC_PASSWORD`. Defaults are the local regtest
  nodes (lab `127.0.0.1:18332`, verifier `127.0.0.1:18342`) with the throwaway regtest password `regtest-only`.
  Never put real RPC passwords, seeds or spending keys into the repository or a receipt.
- **Commands:**

```bash
python3 scripts/miner.py 3 &                     # regtest only: one block every 3 s
export PATH=$PWD/bin:$PATH                       # `shieldstamp` launcher (= python3 -m shieldstamp)

# researcher (lab wallet node)
shieldstamp stamp thesis.md results.csv analysis.py --out receipts

# anyone: what the chain shows
shieldstamp inspect <txid>

# reviewer (their own node; here the separate verifier node, which holds no keys)
shieldstamp verify thesis.md receipts/thesis.md.shieldstamp.json --deadline 2026-12-20T18:59:00Z --min-confirmations 6

# researcher: disclose only line 4 of the thesis; reviewer: check it
shieldstamp excerpt thesis.md receipts/thesis.md.shieldstamp.json --lines 4 --out result.excerpt.json
shieldstamp verify-excerpt result.excerpt.json --deadline 2026-12-20T18:59:00Z
```

Whole recorded demo (stamp, public view, verify, one-line excerpt, two tampering attempts, tests) in one command:

```bash
python3 scripts/demo.py           # writes demo-out/demo-log.jsonl
python3 scripts/render_video.py   # turns that log into demo-out/shieldstamp-demo.mp4 + captions.srt
```

### Testnet

The CLI only needs a `zcashd`-compatible JSON-RPC wallet. On testnet: run `zcashd` with `testnet=1`, fund an
Orchard account from a TAZ faucet, and use `--network test` when stamping and a few confirmations when verifying.
After NU8 on testnet, Sapling deposits are frozen, which does not affect ShieldStamp (Orchard only). This path
uses the same code but was **not exercised** for the submission: the build environment could not reach testnet
faucets or keep a synced testnet node, so the demo runs on regtest, which uses the same consensus code and
Orchard circuits.

## 6. Testing

```bash
python3 -m unittest discover -s tests -t . -v
```

Expected: `Ran 37 tests ... OK` (needs the `zs-crypto` binary built; no node needed). The verification tests
replay a **real stamp transaction captured from the regtest chain** (`tests/fixtures/regtest_stamp.json`) through
librustzcash and orchard. They cover: all three files verify; a modified file fails; another file with this
receipt fails; a forged salt and root in the receipt fail (the chain decides); a wrong viewing key opens nothing;
an unknown txid fails; a node serving different bytes for the txid is caught; a receipt claiming an earlier
block fails; a block outside the best chain fails; minimum confirmations; deadlines by time and height; Merkle
paths for 1 to 17 files; memo parsing; a receipt never contains another file's name or hash. Excerpts: one line
and several lines verify against the real transaction (including a last line without a newline); an edited line,
a line moved to another position, and lines mixed from two documents fail; an excerpt never contains the line
seed, the file hash or any hidden line. `scripts/make_fixture.py` re-creates the fixture from a fresh regtest stamp.

End to end on chain: `scripts/demo.py`. Expected: `VERIFIED` for the file and for a one-line excerpt, and two `NOT VERIFIED` (changed number in the
draft; forged earlier block), as in the demo video.

## 7. Project Limitations

- **Incomplete features:**
  - Demonstrated on regtest only (see [Testnet](#testnet)).
  - CLI only; no web or mobile verifier yet. A light-client verifier (lightwalletd `GetTransaction` plus block
    header checks) would remove the need for the reviewer to run a full node.
  - One wallet backend (`zcashd`), which is being replaced by Zebra + Zallet. The RPC calls used are few and listed above.
- **What a timestamp does and does not prove:**
  - It proves the file existed **no later than** the block. It does not prove who wrote it: anyone holding the
    file can stamp it, and anyone holding a receipt can show it. Authorship needs an extra signature.
  - Block time is set by the miner within consensus limits: later than the median time of the previous 11 blocks
    and at most 90 minutes after it. `--deadline-height` does not depend on miner-chosen time.
  - The reviewer learns the batch size and can keep the receipt; the viewing key keeps working for that account.
  - Excerpts work per line, as split at newline bytes. They reveal the line count and the positions of the
    disclosed lines. Binary files can be stamped and verified whole, but their "lines" are not meaningful excerpts.
- **Known issues:** each stamp creates one more account in the lab wallet; a 0-value note is left unspent there
  (no funds at stake). Each stamp costs one ZIP-317 fee (0.0001 TAZ on regtest for two Orchard actions).

## Existing work and AI assistance

- **Before Build Weekend:** nothing. The idea was chosen and the code written on Saturday 19 December 2026, during the event.
- **Reused:** the JSON-RPC client and the regtest/miner scripts are adapted from Artyom's other Build Weekend
  project, Zcash Arena (same event, same author). `zcashd` (MIT) via the official Docker image. Rust crates from
  librustzcash and orchard (MIT / Apache-2.0) as listed in `zs-crypto/Cargo.lock`. No other third-party code.
- **AI assistance (significant):** the code, tests, this README, the demo script and the video renderer were
  written with Claude (Anthropic) at Artyom's request. Artyom owns the project, reviews it, records the
  narration and is responsible for the submission.
- **Video:** silent screen recording rendered from the real output of `scripts/demo.py` (`demo-out/demo-log.jsonl`);
  no generated imagery. The only cut is the wait for extra blocks, marked "fast-forward" on screen.

## Repository layout

```
shieldstamp/      CLI and protocol: merkle.py, memo.py, core.py (stamp, verify, excerpts), rpc.py, zcrypto.py
zs-crypto/        Rust core on librustzcash + orchard: txid, Orchard trial decryption, UFVK -> UIVK
scripts/          regtest_up.sh, bootstrap.py, miner.py, demo.py, render_video.py, make_fixture.py
tests/            unit tests + a real regtest transaction fixture
demo-out/         demo log, captions, narration script, test output, video
bin/shieldstamp   launcher
```
