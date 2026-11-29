import Toybox.Application;
import Toybox.Lang;
import Toybox.WatchUi;

class Alpha1App extends Application.AppBase {
    private var _field as Alpha1Field? = null;

    public function initialize() {
        AppBase.initialize();
    }

    public function onStop(state as Dictionary?) as Void {
        var f = _field;
        if (f != null) {
            f.dispose();
        }
    }

    public function getInitialView()
            as [WatchUi.Views] or [WatchUi.Views, WatchUi.InputDelegates] {
        var f = new Alpha1Field();
        _field = f;
        return [f];
    }

    public function onSettingsChanged() as Void {
        var f = _field;
        if (f != null) {
            f.onSettingsChanged();
        }
        WatchUi.requestUpdate();
    }
}
