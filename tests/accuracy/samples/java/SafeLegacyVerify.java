import java.security.PublicKey;
import java.security.Signature;

public class SafeLegacyVerify {
    public boolean legacyVerify(PublicKey key, byte[] data, byte[] sigBytes) throws Exception {
        Signature sig = Signature.getInstance("SHA256withRSA");
        sig.initVerify(key);
        sig.update(data);
        return sig.verify(sigBytes);
    }
}
