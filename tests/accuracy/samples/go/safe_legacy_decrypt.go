package main

import (
	"crypto/rand"
	"crypto/rsa"
	"crypto/sha256"
)

func legacyDecrypt(priv *rsa.PrivateKey, ct []byte) ([]byte, error) {
	return rsa.DecryptOAEP(sha256.New(), rand.Reader, priv, ct, nil)
}
