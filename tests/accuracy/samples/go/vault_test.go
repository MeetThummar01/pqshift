package main

import (
	"crypto/rand"
	"crypto/rsa"
	"testing"
)

func TestVaultKey(t *testing.T) {
	_, _ = rsa.GenerateKey(rand.Reader, 2048)
}
