package main

import (
	"crypto/ecdh"
	"crypto/rand"
)

func agreeKey(peer *ecdh.PublicKey) ([]byte, error) {
	priv, err := ecdh.P256().GenerateKey(rand.Reader)
	if err != nil {
		return nil, err
	}
	return priv.ECDH(peer)
}
