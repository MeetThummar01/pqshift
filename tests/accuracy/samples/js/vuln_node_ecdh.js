const crypto = require("crypto");

function deriveSessionKey(peerPubKey) {
  const ecdh = crypto.createECDH("prime256v1");
  ecdh.generateKeys();
  return ecdh.computeSecret(peerPubKey);
}
module.exports = { deriveSessionKey };
