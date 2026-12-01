/*
 * Compatibility shim for running Zotero 1.0.0 (written for Firefox 2) on a later Gecko.
 * Firefox 4 removed the Extension Manager service (@mozilla.org/extensions/manager;1,
 * nsIExtensionManager) that Zotero 1.0.0 asks for its own version and install directory.
 * This component answers those two calls from prefs the launcher sets:
 *   zoteroBridge.zoteroDir      path of the extension directory
 *   zoteroBridge.zoteroVersion  its version
 * Nothing in Zotero's own code is changed.
 */
const Cc = Components.classes, Ci = Components.interfaces;
const CLASS_ID = Components.ID("{3c1f6f2e-7d1b-4a0e-9c53-5d8f4e0b7a11}");
const CONTRACT_ID = "@mozilla.org/extensions/manager;1";

function pref(name) {
  return Cc["@mozilla.org/preferences-service;1"].getService(Ci.nsIPrefBranch).getCharPref(name);
}

function EMShim() { this.wrappedJSObject = this; }
EMShim.prototype = {
  QueryInterface: function (iid) {
    if (iid.equals(Ci.nsISupports)) return this;
    throw Components.results.NS_ERROR_NO_INTERFACE;
  },
  getItemForID: function (id) { return { id: id, version: pref("zoteroBridge.zoteroVersion") }; },
  getInstallLocation: function (id) {
    return {
      getItemLocation: function (id2) {
        var f = Cc["@mozilla.org/file/local;1"].createInstance(Ci.nsILocalFile);
        f.initWithPath(pref("zoteroBridge.zoteroDir"));
        return f;
      }
    };
  }
};

var factory = {
  createInstance: function (outer, iid) {
    if (outer) throw Components.results.NS_ERROR_NO_AGGREGATION;
    return new EMShim().QueryInterface(iid);
  }
};
function NSGetFactory(cid) { return factory; }
