const crypto = require("crypto");

function signInstruction(privateKeyPem, payload) {
  const signer = crypto.createSign("SHA256");
  signer.update(payload);
  return signer.sign(privateKeyPem, "base64");
}
module.exports = { signInstruction };
