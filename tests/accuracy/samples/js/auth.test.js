const crypto = require("crypto");

test("generates test RSA keypair", () => {
  const { publicKey } = crypto.generateKeyPairSync("rsa", { modulusLength: 2048 });
  expect(publicKey).toBeTruthy();
});
