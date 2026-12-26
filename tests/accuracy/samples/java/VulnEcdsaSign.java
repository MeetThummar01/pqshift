import java.security.PrivateKey;
import java.security.Signature;

public class VulnEcdsaSign {
    public byte[] sign(PrivateKey key, byte[] msg) throws Exception {
        Signature sig = Signature.getInstance("SHA256withECDSA");
        sig.initSign(key);
        sig.update(msg);
        return sig.sign();
    }
}
