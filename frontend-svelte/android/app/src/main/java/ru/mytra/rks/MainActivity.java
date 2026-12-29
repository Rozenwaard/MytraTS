package ru.mytra.rks;

import android.os.Bundle;
import androidx.activity.EdgeToEdge;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    @Override
    public void onCreate(Bundle savedInstanceState) {
        // SystemBars.insetsHandling=css ожидает edge-to-edge: на WebView >= 140
        // он отдаёт safe-area только CSS-переменной. Без этого WebView уже
        // исключает системную панель, и отступ таббара учитывается дважды.
        EdgeToEdge.enable(this);
        registerPlugin(CameraStreamPlugin.class);
        registerPlugin(AppUpdaterPlugin.class);
        super.onCreate(savedInstanceState);
    }
}
