//! zs-crypto: the small Rust core of ShieldStamp.
//!
//! It uses the official Zcash Rust libraries (librustzcash, orchard) to do the two
//! things a ShieldStamp verifier must not take on trust from anyone else:
//!
//! 1. `txid`: parse the raw transaction bytes and compute their txid (ZIP-244),
//!    so a node cannot hand the verifier different bytes than the ones mined.
//! 2. `decrypt`: trial-decrypt every Orchard action of that transaction with the
//!    disclosed incoming viewing key and return value + memo of the notes it opens.
//!
//! `uivk` turns a unified full viewing key (as exported by zcashd) into an
//! Orchard-only unified incoming viewing key: the smallest key that can open the
//! stamp note and nothing that was ever spent or sent from that account.
//!
//! All commands print one JSON object on stdout. Exit code 0 on success, 2 on error.

use std::io::Read;

use orchard::keys::{FullViewingKey, IncomingViewingKey, Scope};
use serde_json::json;
use zcash_address::unified::{Container, Encoding, Fvk, Ivk, Revision, Ufvk, Uitem, Uivk};
use zcash_primitives::transaction::Transaction;
use zcash_protocol::consensus::{BranchId, NetworkType};

fn net_name(n: NetworkType) -> &'static str {
    match n {
        NetworkType::Main => "main",
        NetworkType::Test => "test",
        NetworkType::Regtest => "regtest",
    }
}

fn fail(msg: impl std::fmt::Display) -> ! {
    println!("{}", json!({ "ok": false, "error": msg.to_string() }));
    std::process::exit(2)
}

/// UFVK string -> Orchard-only UIVK string (external scope).
fn uivk_from_ufvk(ufvk: &str) -> (NetworkType, String) {
    let (net, _rev, ufvk) = Ufvk::decode(ufvk.trim()).unwrap_or_else(|e| fail(format!("bad UFVK: {e}")));
    let fvk_bytes = ufvk
        .items()
        .into_iter()
        .find_map(|i| match i {
            Fvk::Orchard(b) => Some(b),
            _ => None,
        })
        .unwrap_or_else(|| fail("UFVK has no Orchard component"));
    let fvk = FullViewingKey::from_bytes(&fvk_bytes).unwrap_or_else(|| fail("invalid Orchard FVK"));
    let ivk = fvk.to_ivk(Scope::External).to_bytes();
    let uivk = Uivk::try_from_items(Revision::R0, vec![Uitem::Data(Ivk::Orchard(ivk))])
        .unwrap_or_else(|e| fail(format!("cannot build UIVK: {e}")));
    (net, uivk.encode(&net))
}

/// UIVK string -> Orchard incoming viewing key.
fn orchard_ivk(uivk: &str) -> (NetworkType, IncomingViewingKey) {
    let (net, _rev, uivk) = Uivk::decode(uivk.trim()).unwrap_or_else(|e| fail(format!("bad UIVK: {e}")));
    let raw = uivk
        .items()
        .into_iter()
        .find_map(|i| match i {
            Ivk::Orchard(b) => Some(b),
            _ => None,
        })
        .unwrap_or_else(|| fail("UIVK has no Orchard component"));
    let ivk = Option::from(IncomingViewingKey::from_bytes(&raw)).unwrap_or_else(|| fail("invalid Orchard IVK"));
    (net, ivk)
}

fn read_tx(hex_str: &str) -> (Transaction, Vec<u8>) {
    let bytes = hex::decode(hex_str.trim()).unwrap_or_else(|e| fail(format!("raw tx is not hex: {e}")));
    if bytes.len() < 12 {
        fail("raw tx too short");
    }
    // v5+ header: version(4) | version group id(4) | consensus branch id(4)
    let branch_u32 = u32::from_le_bytes(bytes[8..12].try_into().unwrap());
    let branch = BranchId::try_from(branch_u32).unwrap_or_else(|_| fail(format!("unknown branch id {branch_u32:#x}")));
    let tx = Transaction::read(&bytes[..], branch).unwrap_or_else(|e| fail(format!("cannot parse tx: {e}")));
    (tx, bytes)
}

fn read_arg_or_stdin(arg: Option<&String>) -> String {
    match arg.map(|s| s.as_str()) {
        Some("-") | None => {
            let mut s = String::new();
            std::io::stdin().read_to_string(&mut s).unwrap_or_else(|e| fail(e));
            s
        }
        Some(s) => s.to_string(),
    }
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    match args.get(1).map(|s| s.as_str()) {
        Some("uivk") => {
            let ufvk = read_arg_or_stdin(args.get(2));
            let (net, uivk) = uivk_from_ufvk(&ufvk);
            println!("{}", json!({ "ok": true, "network": net_name(net), "uivk": uivk }));
        }
        Some("txid") => {
            let raw = read_arg_or_stdin(args.get(2));
            let (tx, _) = read_tx(&raw);
            println!("{}", json!({ "ok": true, "txid": tx.txid().to_string() }));
        }
        Some("decrypt") => {
            let uivk = args.get(2).unwrap_or_else(|| fail("usage: zs-crypto decrypt <uivk> [rawtx-hex|-]"));
            let (net, ivk) = orchard_ivk(uivk);
            let raw = read_arg_or_stdin(args.get(3));
            let (tx, bytes) = read_tx(&raw);
            let mut outputs = vec![];
            let mut n_actions = 0;
            if let Some(bundle) = tx.orchard_bundle() {
                n_actions = bundle.actions().len();
                for (idx, _ivk, note, _addr, memo) in bundle.decrypt_outputs_with_keys(&[ivk]) {
                    outputs.push(json!({
                        "action": idx,
                        "value_zat": note.value().inner(),
                        "memo_hex": hex::encode(memo),
                    }));
                }
            }
            println!(
                "{}",
                json!({
                    "ok": true,
                    "network": net_name(net),
                    "txid": tx.txid().to_string(),
                    "tx_version": format!("{:?}", tx.version()),
                    "size": bytes.len(),
                    "orchard_actions": n_actions,
                    "transparent_in": tx.transparent_bundle().map(|b| b.vin().len()).unwrap_or(0),
                    "transparent_out": tx.transparent_bundle().map(|b| b.vout().len()).unwrap_or(0),
                    "sapling_spends": tx.sapling_bundle().map(|b| b.shielded_spends().len()).unwrap_or(0),
                    "sapling_outputs": tx.sapling_bundle().map(|b| b.shielded_outputs().len()).unwrap_or(0),
                    "decrypted": outputs,
                })
            );
        }
        _ => fail("usage: zs-crypto uivk <ufvk> | txid <rawtx-hex> | decrypt <uivk> <rawtx-hex>"),
    }
}
