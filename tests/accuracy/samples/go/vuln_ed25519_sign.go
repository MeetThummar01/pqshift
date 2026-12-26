package main

import "crypto/ed25519"

func signAudit(priv ed25519.PrivateKey, msg []byte) []byte {
	return ed25519.Sign(priv, msg)
}
