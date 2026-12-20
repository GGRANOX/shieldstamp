ShieldStamp: private timestamps for research on Zcash
Category III: Records & Verification

Prove a file, or a single line of it, existed before a date without publishing the file, its hash or who you are. ShieldStamp puts a Merkle root of your files into the encrypted Orchard memo of one shielded transaction. Later you give a reviewer one file (or one line) and its receipt, and they verify it on their own Zcash node: txid recomputed with librustzcash, memo decrypted with a one-note viewing key, block and deadline checked. Everything else stays private.

Runs on a local regtest network of real zcashd nodes, test coins only. Built during the event with significant AI assistance (Claude), disclosed in the README.

Repo: https://github.com/GGRANOX/shieldstamp
Commit: <full commit hash>
Artyom (@GGRANOX), solo
