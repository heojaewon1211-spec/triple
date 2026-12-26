package app.triple.phone;

import static org.junit.Assert.*;

import org.junit.Test;

public class SecretTest {
    /** The same numbers stand in tests/test_v270_android.py: both sides reckon alike. */
    @Test public void bothSidesReckonAlike() throws Exception {
        byte[] key = Secret.key("ABCD2345", "certificate".getBytes("UTF-8"));
        assertEquals("1df0e4abdd838a9e29a625bc82127a4724616674e94f0ebdc337a84a468537dd", Secret.hex(key));
        assertEquals("1d065a01498fcd354fc22b218340fcd7dc649abf09b6c29c9f9d2d18e9e68974", Secret.proof(key, "pc", "nonce"));
    }

    @Test public void codesDiffer() {
        assertTrue(Secret.newCode().matches("[2-9A-HJKMNP-Z]{8}"));
        assertNotEquals(Secret.newCode(), Secret.newCode());
        assertEquals(64, Secret.newToken().length());
        assertTrue(Secret.same("a", "a") && !Secret.same("a", "b"));
    }
}
