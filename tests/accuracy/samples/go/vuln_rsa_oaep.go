package main

import (
	"crypto/rand"
	"crypto/rsa"
	"crypto/sha256"
)

func encryptCard(pub *rsa.PublicKey, msg []byte) ([]byte, error) {
	return rsa.EncryptOAEP(sha256.New(), rand.Reader, pub, msg, nil)
}
