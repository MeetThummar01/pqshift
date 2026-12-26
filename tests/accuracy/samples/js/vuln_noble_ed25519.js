import { ed25519 } from "@noble/curves/ed25519";

export function signEntry(privKey, msg) {
  return ed25519.sign(msg, privKey);
}
