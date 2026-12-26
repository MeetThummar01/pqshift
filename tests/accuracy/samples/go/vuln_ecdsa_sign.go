package main

import (
	"crypto/ecdsa"
	"crypto/rand"
)

func signDigest(priv *ecdsa.PrivateKey, digest []byte) ([]byte, error) {
	return ecdsa.SignASN1(rand.Reader, priv, digest)
}
