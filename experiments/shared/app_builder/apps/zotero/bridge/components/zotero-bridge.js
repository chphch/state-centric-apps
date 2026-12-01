/*
 * Zotero bridge: a Firefox extension component that listens on a loopback TCP port
 * (pref "zoteroBridge.port", default 23200) and, for each request line
 *   {"code": "<javascript>", "args": <json>}
 * runs the code as the body of function(Zotero, args, Components) in chrome scope and
 * answers one line  {"ok": true, "value": <json>}  or  {"ok": false, "error": "<text>"}.
 * Zotero is the object the Zotero XPCOM service hands to other extensions
 * (Components.classes['@zotero.org/Zotero;1'].getService(Ci.nsISupports).wrappedJSObject).
 * The component starts when the profile is ready (category profile-after-change).
 */
const Cc = Components.classes, Ci = Components.interfaces;
const CLASS_ID = Components.ID("{6d7b1c7e-1f5a-4a55-9a63-1c2f3a9d51a0}");
const CLASS_NAME = "ZoteroBridge";
const CONTRACT_ID = "@dataact.local/zotero-bridge;1";

function utf8ToStr(s) { try { return decodeURIComponent(escape(s)); } catch (e) { return s; } }
function strToUtf8(s) { return unescape(encodeURIComponent(s)); }

function zoteroObject() {
  return Cc["@zotero.org/Zotero;1"].getService(Ci.nsISupports).wrappedJSObject;
}

function run(req) {
  try {
    var Zotero = null;
    try { Zotero = zoteroObject(); } catch (e) { if (!req.noZotero) throw e; }
    var f = new Function("Zotero", "args", "Components", req.code);
    var value = f.call(null, Zotero, req.args, Components);
    var out = JSON.stringify(value === undefined ? null : value);
    return '{"ok":true,"value":' + (out === undefined ? "null" : out) + "}";
  } catch (e) {
    var msg = (e && (e.message || e.toString())) + (e && e.stack ? "\n" + e.stack : "");
    return JSON.stringify({ ok: false, error: String(msg) });
  }
}

function Bridge() { this.wrappedJSObject = this; }
Bridge.prototype = {
  classID: CLASS_ID,
  classDescription: CLASS_NAME,
  contractID: CONTRACT_ID,
  QueryInterface: function (iid) {
    if (iid.equals(Ci.nsIObserver) || iid.equals(Ci.nsIServerSocketListener) || iid.equals(Ci.nsISupports)) return this;
    throw Components.results.NS_ERROR_NO_INTERFACE;
  },
  observe: function (subject, topic, data) {
    if (topic == "profile-after-change") this.start();
  },
  start: function () {
    var port = 23200;
    try { port = Cc["@mozilla.org/preferences-service;1"].getService(Ci.nsIPrefBranch).getIntPref("zoteroBridge.port"); } catch (e) {}
    this.server = Cc["@mozilla.org/network/server-socket;1"].createInstance(Ci.nsIServerSocket);
    this.server.init(port, true, -1); // loopback only
    this.server.asyncListen(this);
  },
  onSocketAccepted: function (server, transport) {
    var input = transport.openInputStream(0, 0, 0).QueryInterface(Ci.nsIAsyncInputStream);
    var output = transport.openOutputStream(1, 0, 0); // blocking writes
    var sis = Cc["@mozilla.org/scriptableinputstream;1"].createInstance(Ci.nsIScriptableInputStream);
    sis.init(input);
    var buf = "";
    var main = Cc["@mozilla.org/thread-manager;1"].getService(Ci.nsIThreadManager).mainThread;
    var reader = {
      onInputStreamReady: function (stream) {
        try {
          var n = stream.available();
          if (n > 0) buf += sis.read(n);
        } catch (e) { // closed
          try { transport.close(0); } catch (e2) {}
          return;
        }
        var i;
        while ((i = buf.indexOf("\n")) >= 0) {
          var line = buf.substring(0, i); buf = buf.substring(i + 1);
          var reply;
          try { reply = run(JSON.parse(utf8ToStr(line))); }
          catch (e) { reply = JSON.stringify({ ok: false, error: "bad request: " + e }); }
          var data = strToUtf8(reply) + "\n";
          output.write(data, data.length);
        }
        try { input.asyncWait(reader, 0, 0, main); } catch (e) { try { transport.close(0); } catch (e2) {} }
      }
    };
    input.asyncWait(reader, 0, 0, main);
  },
  onStopListening: function () {}
};

var factory = {
  createInstance: function (outer, iid) {
    if (outer) throw Components.results.NS_ERROR_NO_AGGREGATION;
    return new Bridge().QueryInterface(iid);
  }
};

var module = {
  registerSelf: function (compMgr, fileSpec, location, type) {
    compMgr = compMgr.QueryInterface(Ci.nsIComponentRegistrar);
    compMgr.registerFactoryLocation(CLASS_ID, CLASS_NAME, CONTRACT_ID, fileSpec, location, type);
    Cc["@mozilla.org/categorymanager;1"].getService(Ci.nsICategoryManager)
      .addCategoryEntry("profile-after-change", CLASS_NAME, CONTRACT_ID, true, true);
  },
  unregisterSelf: function (compMgr, location, loaderStr) {
    Cc["@mozilla.org/categorymanager;1"].getService(Ci.nsICategoryManager)
      .deleteCategoryEntry("profile-after-change", CLASS_NAME, true);
  },
  getClassObject: function (compMgr, cid, iid) {
    if (!iid.equals(Ci.nsIFactory)) throw Components.results.NS_ERROR_NOT_IMPLEMENTED;
    if (!cid.equals(CLASS_ID)) throw Components.results.NS_ERROR_NO_INTERFACE;
    return factory;
  },
  canUnload: function () { return true; }
};

function NSGetModule(compMgr, fileSpec) { return module; }
// Gecko 2 and later load the component named in chrome.manifest through NSGetFactory.
function NSGetFactory(cid) { return factory; }
