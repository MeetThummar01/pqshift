package main

import (
	"crypto/aes"
	"crypto/cipher"
	"crypto/hmac"
	"crypto/sha256"
)

func sealAndMac(key, macKey, nonce, plain []byte) ([]byte, []byte, error) {
	block, err := aes.NewCipher(key)
	if err != nil {
		return nil, nil, err
	}
	gcm, err := cipher.NewGCM(block)
	if err != nil {
		return nil, nil, err
	}
	ct := gcm.Seal(nil, nonce, plain, nil)
	mac := hmac.New(sha256.New, macKey)
	mac.Write(ct)
	return ct, mac.Sum(nil), nil
}
