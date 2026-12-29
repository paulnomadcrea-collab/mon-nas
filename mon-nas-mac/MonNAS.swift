// Mon NAS : client Mac. Affiche le tableau de bord du NAS et connecte son disque au Finder.
import AppKit
import Foundation
import ServiceManagement
import WebKit

// MARK: - Réglages

struct Reglages {
    private static let d = UserDefaults.standard
    static var adresse: String { get { d.string(forKey: "adresse") ?? "" } set { d.set(newValue, forKey: "adresse") } }
    /// Adresse de secours facultative, utilisée quand la première ne répond pas.
    static var dehors: String { get { d.string(forKey: "dehors") ?? "" } set { d.set(newValue, forKey: "dehors") } }
    /// Celle des deux qui a répondu en dernier.
    static var active = adresse
    static var utilisateur: String { get { d.string(forKey: "utilisateur") ?? "" } set { d.set(newValue, forKey: "utilisateur") } }
    static var partage: String { get { d.string(forKey: "partage") ?? "" } set { d.set(newValue, forKey: "partage") } }
    static var auto: Bool { get { d.bool(forKey: "auto") } set { d.set(newValue, forKey: "auto") } }

    static var tailscaleAuto: Bool { get { d.object(forKey: "tailscaleAuto") as? Bool ?? true } set { d.set(newValue, forKey: "tailscaleAuto") } }
    /// Vrai si l'une des adresses passe par Tailscale : nom en .ts.net ou adresse de 100.64.0.0 à 100.127.255.255.
    static var parTailscale: Bool {
        [adresse, dehors].contains { a in
            guard let h = url(a)?.host?.lowercased() else { return false }
            let n = h.split(separator: ".").compactMap { Int($0) }
            return h.hasSuffix(".ts.net") || (n.count == 4 && n[0] == 100 && (64...127).contains(n[1]))
        }
    }

    static var web: URL? { url(active) }
    static func url(_ a: String) -> URL? { a.isEmpty ? nil : URL(string: (a.contains("://") ? "" : "http://") + a + "/") }
    static var hote: String { web?.host ?? "" }

    /// Adresse du disque, sans mot de passe : c'est macOS qui le demande et le garde.
    static var smb: URL? {
        guard !hote.isEmpty else { return nil }
        var c = URLComponents()
        c.scheme = "smb"
        c.host = hote
        if !utilisateur.isEmpty { c.user = utilisateur }
        c.path = "/" + partage
        return c.url
    }

    /// Accepte « https://nas.exemple.ts.net », « http://nom.local:8080/ », « nom.local » ou « 192.168.1.50:8080 ».
    static func nettoyer(_ saisie: String) -> String? {
        var s = saisie.trimmingCharacters(in: .whitespacesAndNewlines)
        var https = s.lowercased().hasPrefix("https://")
        let schema = s.range(of: "://") != nil
        if let r = s.range(of: "://") { s = String(s[r.upperBound...]) }
        s = s.split(separator: "/").first.map(String.init) ?? ""
        guard !s.isEmpty, let u = URL(string: "http://" + s), let h = u.host, !h.isEmpty, u.user == nil else { return nil }
        // Un nom Tailscale sans port désigne l'accès chiffré fourni par « tailscale serve ».
        if !schema && u.port == nil && h.lowercased().hasSuffix(".ts.net") { https = true }
        if https { return "https://" + h + (u.port.map { ":" + String($0) } ?? "") }
        return h + ":" + String(u.port ?? 8080)
    }
}

// MARK: - Disque réseau

struct Volume {
    let dossier: URL
    let distant: URL
    var partage: String { distant.lastPathComponent == "/" ? "" : distant.lastPathComponent }
}

enum Disque {
    /// Volumes SMB déjà montés. À appeler hors du fil principal : un NAS éteint peut bloquer.
    static func montes() -> [Volume] {
        let cles: [URLResourceKey] = [.volumeURLForRemountingKey]
        let urls = FileManager.default.mountedVolumeURLs(includingResourceValuesForKeys: cles, options: []) ?? []
        return urls.compactMap { u in
            guard let v = try? u.resourceValues(forKeys: Set(cles)), let d = v.volumeURLForRemounting,
                  d.scheme == "smb" else { return nil }
            return Volume(dossier: u, distant: d)
        }
    }

    static func leMien(partage: String, hote: String) -> Volume? {
        montes().first { v in
            if !partage.isEmpty { return v.partage.lowercased() == partage.lowercased() }
            return v.distant.host?.lowercased() == hote.lowercased()
        }
    }

    /// Monte le partage sans ouvrir de fenêtre. Renvoie nil si tout va bien, sinon l'erreur (vide si annulé).
    static func monter(_ url: URL) -> String? {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/osascript")
        p.arguments = ["-e", "on run argv", "-e", "mount volume (item 1 of argv)", "-e", "end run", url.absoluteString]
        let erreurs = Pipe()
        p.standardError = erreurs
        p.standardOutput = FileHandle.nullDevice
        do { try p.run() } catch { return error.localizedDescription }
        let texte = String(data: erreurs.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
        p.waitUntilExit()
        if p.terminationStatus == 0 { return nil }
        return texte.contains("-128") ? "" : texte
    }
}

// MARK: - Tailscale

/// Pilote l'app Tailscale installée sur ce Mac. Le compte et les clés restent dans Tailscale : rien n'est lu ni gardé ici.
enum Tailscale {
    enum Etat: Equatable { case inconnu, absent, ferme, arrete, deconnecte, approbation, demarrage, connecte }
    struct Appareil { let nom: String; let enLigne: Bool }
    struct Releve { var etat: Etat; var appareils: [Appareil] }

    private static let identifiants = ["io.tailscale.ipn.macsys", "io.tailscale.ipn.macos"]  // site officiel, App Store

    static func app() -> URL? {
        if let u = identifiants.compactMap({ NSWorkspace.shared.urlForApplication(withBundleIdentifier: $0) }).first { return u }
        let u = URL(fileURLWithPath: "/Applications/Tailscale.app")
        return FileManager.default.fileExists(atPath: u.path) ? u : nil
    }

    private static func ouverte() -> Bool {
        identifiants.contains { !NSRunningApplication.runningApplications(withBundleIdentifier: $0).isEmpty }
    }

    /// Lance une commande Tailscale et l'interrompt si elle attend trop longtemps.
    private static func commande(_ arguments: [String], delai: Double) -> Data? {
        guard let app = app() else { return nil }
        let p = Process()
        p.executableURL = app.appendingPathComponent("Contents/MacOS/Tailscale")
        p.arguments = arguments
        var env = ProcessInfo.processInfo.environment
        env["TAILSCALE_BE_CLI"] = "1"
        p.environment = env
        let sortie = Pipe()
        p.standardOutput = sortie
        p.standardError = FileHandle.nullDevice
        p.standardInput = FileHandle.nullDevice
        do { try p.run() } catch { return nil }
        DispatchQueue.global().asyncAfter(deadline: .now() + delai) { if p.isRunning { p.terminate() } }
        let d = sortie.fileHandleForReading.readDataToEndOfFile()
        p.waitUntilExit()
        return d
    }

    /// À appeler hors du fil principal.
    static func lire() -> Releve {
        guard app() != nil else { return Releve(etat: .absent, appareils: []) }
        guard ouverte() else { return Releve(etat: .ferme, appareils: []) }
        guard let d = commande(["status", "--json"], delai: 8) else { return Releve(etat: .inconnu, appareils: []) }
        return analyser(d)
    }

    static func analyser(_ d: Data) -> Releve {
        guard let j = (try? JSONSerialization.jsonObject(with: d)) as? [String: Any] else { return Releve(etat: .demarrage, appareils: []) }
        let etat: Etat
        switch j["BackendState"] as? String ?? "" {
        case "Running": etat = .connecte
        case "Stopped": etat = .arrete
        case "NeedsLogin": etat = .deconnecte
        case "NeedsMachineAuth": etat = .approbation
        default: etat = .demarrage
        }
        let pairs = (j["Peer"] as? [String: Any] ?? [:]).values.compactMap { $0 as? [String: Any] }
        let appareils = pairs.map { a -> Appareil in
            let nom = a["DNSName"] as? String ?? a["HostName"] as? String ?? ""
            return Appareil(nom: nom.split(separator: ".").first.map(String.init) ?? "Appareil", enLigne: a["Online"] as? Bool ?? false)
        }
        return Releve(etat: etat, appareils: appareils.sorted { $0.enLigne != $1.enLigne ? $0.enLigne : $0.nom < $1.nom })
    }

    /// Ouvre Tailscale si besoin, l'active, puis attend la connexion. À appeler hors du fil principal.
    static func activer() -> Releve {
        guard let app = app() else { return Releve(etat: .absent, appareils: []) }
        if !ouverte() {
            let c = NSWorkspace.OpenConfiguration()
            c.activates = false
            c.hides = true
            NSWorkspace.shared.openApplication(at: app, configuration: c, completionHandler: nil)
        }
        var r = lire()
        var demande = false, deconnecteVu = false
        for _ in 0..<25 {
            switch r.etat {
            case .connecte, .absent, .approbation: return r
            case .deconnecte where deconnecteVu: return r
            case .arrete where !demande:
                demande = true
                _ = commande(["up"], delai: 15)
            case .deconnecte: deconnecteVu = true  // peut s'afficher un instant au démarrage : on relit une fois
            default: break
            }
            Thread.sleep(forTimeInterval: 1)
            r = lire()
        }
        return r
    }

    static func texte(_ e: Etat) -> String {
        switch e {
        case .connecte: return "Tailscale : connecté"
        case .absent: return "Tailscale n'est pas installé"
        case .ferme: return "Tailscale : fermé"
        case .arrete: return "Tailscale : désactivé"
        case .deconnecte: return "Tailscale : compte déconnecté"
        case .approbation: return "Tailscale : Mac à approuver"
        case .demarrage: return "Tailscale : connexion en cours…"
        case .inconnu: return "Tailscale : état inconnu"
        }
    }
}

// MARK: - Fenêtre de réglages

@MainActor
final class FenetreReglages: NSObject {
    let fenetre: NSWindow
    private let adresse = NSTextField(string: "")
    private let dehors = NSTextField(string: "")
    private let partage = NSTextField(string: "")
    private let utilisateur = NSTextField(string: "")
    private let auto = NSButton(checkboxWithTitle: "Connecter le disque à l'ouverture de l'app", target: nil, action: nil)
    private let tailscale = NSButton(checkboxWithTitle: "Activer Tailscale tout seul quand le NAS en a besoin", target: nil, action: nil)
    private let session = NSButton(checkboxWithTitle: "Lancer l'app à l'ouverture de session", target: nil, action: nil)
    private let etat = NSTextField(wrappingLabelWithString: "")
    private let valider = NSButton(title: "Enregistrer", target: nil, action: nil)
    var enregistre: () -> Void = {}

    init(titre: String) {
        fenetre = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 460, height: 490),
                           styleMask: [.titled, .closable], backing: .buffered, defer: false)
        super.init()
        fenetre.title = titre
        fenetre.isReleasedWhenClosed = false
        adresse.placeholderString = "https://nom-du-mac.xxxx.ts.net"
        dehors.placeholderString = "Facultatif"
        partage.placeholderString = "Nom du disque externe"
        utilisateur.placeholderString = "Résultat de la commande whoami sur le NAS"
        valider.target = self
        valider.action = #selector(enregistrer)
        valider.keyEquivalent = "\r"
        valider.bezelStyle = .rounded
        etat.textColor = .secondaryLabelColor

        let pile = NSStackView(views: [
            etiquette("Adresse du NAS"), adresse,
            etiquette("Adresse de secours, si la première ne répond pas"), dehors,
            etiquette("Nom du disque partagé"), partage,
            etiquette("Utilisateur de l'ancien MacBook"), utilisateur,
            auto, tailscale, session, etat, valider])
        pile.orientation = .vertical
        pile.alignment = .leading
        pile.spacing = 8
        pile.edgeInsets = NSEdgeInsets(top: 20, left: 24, bottom: 20, right: 24)
        for champ in [adresse, dehors, partage, utilisateur, etat] {
            champ.translatesAutoresizingMaskIntoConstraints = false
            champ.widthAnchor.constraint(equalToConstant: 412).isActive = true
        }
        for champ in [adresse, dehors, partage, utilisateur] { pile.setCustomSpacing(16, after: champ) }
        fenetre.contentView = pile
    }

    private func etiquette(_ t: String) -> NSTextField { NSTextField(labelWithString: t) }

    func montrer() {
        adresse.stringValue = Reglages.adresse
        dehors.stringValue = Reglages.dehors
        partage.stringValue = Reglages.partage
        utilisateur.stringValue = Reglages.utilisateur
        auto.state = Reglages.auto || Reglages.adresse.isEmpty ? .on : .off
        tailscale.state = Reglages.tailscaleAuto ? .on : .off
        session.state = SMAppService.mainApp.status == .enabled ? .on : .off
        etat.stringValue = "Le mot de passe du disque est demandé par macOS et gardé dans ton trousseau."
        fenetre.center()
        fenetre.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        guard Reglages.partage.isEmpty else { return }
        // Un disque réseau déjà ouvert dans le Finder donne les bonnes valeurs.
        DispatchQueue.global().async {
            let v = Disque.montes().first
            DispatchQueue.main.async {
                guard let v = v, self.partage.stringValue.isEmpty, !v.partage.isEmpty else { return }
                self.partage.stringValue = v.partage
                if self.utilisateur.stringValue.isEmpty { self.utilisateur.stringValue = v.distant.user ?? "" }
                self.etat.stringValue = "J'ai repris le disque réseau « \(v.partage) », déjà connecté à ce Mac. Corrige si ce n'est pas le bon."
            }
        }
    }

    @objc private func enregistrer() {
        guard let a = Reglages.nettoyer(adresse.stringValue), let url = Reglages.url(a) else {
            etat.stringValue = "Cette adresse n'est pas valide. Exemple : nom-du-mac.local:8080"
            return
        }
        let saisie = dehors.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
        let b = saisie.isEmpty ? "" : Reglages.nettoyer(saisie)
        guard let b = b else {
            etat.stringValue = "L'adresse de secours n'est pas valide. Exemple : 100.101.102.103:8080"
            return
        }
        valider.isEnabled = false
        etat.stringValue = "Je cherche le NAS…"
        Sonde.premiere([url, Reglages.url(b)].compactMap { $0 }) { trouvee in
            self.valider.isEnabled = true
            guard let trouvee = trouvee else {
                self.etat.stringValue = "Le NAS ne répond pas. Vérifie l'adresse, que l'ancien MacBook est allumé et que "
                    + "Mon NAS a accès au réseau local (Réglages Système > Confidentialité et sécurité > Réseau local)."
                return
            }
            Reglages.adresse = a
            Reglages.dehors = b
            Reglages.active = trouvee == url ? a : b
            Reglages.partage = self.partage.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
            Reglages.utilisateur = self.utilisateur.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
            Reglages.auto = self.auto.state == .on
            Reglages.tailscaleAuto = self.tailscale.state == .on
            self.reglerSession(self.session.state == .on)
            self.fenetre.close()
            self.enregistre()
        }
    }

    private func reglerSession(_ actif: Bool) {
        let service = SMAppService.mainApp
        guard actif != (service.status == .enabled) else { return }
        do {
            if actif { try service.register() } else { try service.unregister() }
        } catch {
            alerter("Lancement automatique impossible", "Ajoute Mon NAS toi-même dans Réglages Système > Général > Ouverture.")
        }
    }
}

// MARK: - Présence du NAS

enum Sonde {
    /// Essaie les adresses dans l'ordre et renvoie la première qui répond.
    static func premiere(_ urls: [URL], _ fin: @escaping (URL?) -> Void) {
        guard let u = urls.first else { return fin(nil) }
        tester(u) { ok in if ok { fin(u) } else { premiere(Array(urls.dropFirst()), fin) } }
    }

    static func tester(_ base: URL, _ fin: @escaping (Bool) -> Void) {
        var r = URLRequest(url: base.appendingPathComponent("manifest.webmanifest"))
        r.timeoutInterval = 5
        r.cachePolicy = .reloadIgnoringLocalCacheData
        URLSession.shared.dataTask(with: r) { donnees, _, _ in
            let texte = donnees.flatMap { String(data: $0, encoding: .utf8) } ?? ""
            DispatchQueue.main.async { fin(texte.contains("\"Mon NAS\"")) }
        }.resume()
    }
}

@MainActor
func alerter(_ titre: String, _ detail: String) {
    let a = NSAlert()
    a.messageText = titre
    a.informativeText = detail
    NSApp.activate(ignoringOtherApps: true)
    a.runModal()
}

// MARK: - Application

@MainActor
final class App: NSObject, NSApplicationDelegate, NSMenuDelegate, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate {
    private var fenetre: NSWindow!
    private var web: WKWebView!
    private var absence: NSStackView!
    private var element: NSStatusItem!
    private let reglages = FenetreReglages(titre: "Réglages de Mon NAS")
    private var enLigne = false
    private var charge = false
    private var montage = false
    private var volume: Volume?
    private var destinations: [ObjectIdentifier: URL] = [:]
    private var tailscale = Tailscale.Releve(etat: .inconnu, appareils: [])
    private var activation = false
    private let titreAbsence = NSTextField(labelWithString: "Le NAS ne répond pas")
    private let detailAbsence = NSTextField(wrappingLabelWithString: "")
    private let boutonTailscale = NSButton(title: "Activer Tailscale", target: nil, action: nil)

    func applicationDidFinishLaunching(_ notification: Notification) {
        construireMenu()
        construireFenetre()
        element = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
        element.button?.image = NSImage(systemSymbolName: "externaldrive.connected.to.line.below", accessibilityDescription: "Mon NAS")
        let menu = NSMenu()
        menu.delegate = self
        element.menu = menu
        reglages.enregistre = { [weak self] in
            self?.charge = false
            self?.montrerFenetre()
            self?.verifier { ok in if ok && Reglages.auto { self?.connecter(ouvrir: false) } }
        }
        _ = Timer.scheduledTimer(withTimeInterval: 15, repeats: true) { [weak self] _ in
            DispatchQueue.main.async { self?.verifier() }
        }
        _ = NSWorkspace.shared.notificationCenter.addObserver(forName: NSWorkspace.didWakeNotification, object: nil, queue: .main) { [weak self] _ in
            // le Wi-Fi met quelques secondes à revenir
            DispatchQueue.main.asyncAfter(deadline: .now() + 6) { self?.verifier() }
        }
        if Reglages.adresse.isEmpty {
            reglages.montrer()
        } else {
            montrerFenetre()
            verifier { [weak self] ok in
                if ok { if Reglages.auto { self?.connecter(ouvrir: false) } } else { self?.activerSiBesoin() }
            }
            lireTailscale()
        }
    }

    // MARK: Tailscale

    /// Au lancement et à la réouverture seulement : si tu désactives Tailscale exprès, l'app ne le rallume pas dans ton dos.
    private func activerSiBesoin() {
        if Reglages.tailscaleAuto && Reglages.parTailscale { lancerTailscale() } else { lireTailscale() }
    }

    private func lancerTailscale() {
        guard !activation else { return }
        activation = true
        expliquerAbsence()
        DispatchQueue.global().async {
            let r = Tailscale.activer()
            DispatchQueue.main.async {
                self.activation = false
                self.tailscale = r
                self.expliquerAbsence()
                guard r.etat == .connecte else { return }
                self.verifier { ok in if ok && Reglages.auto { self.connecter(ouvrir: false) } }
            }
        }
    }

    private func lireTailscale() {
        guard !activation else { return }
        DispatchQueue.global().async {
            let r = Tailscale.lire()
            DispatchQueue.main.async {
                guard !self.activation else { return }
                self.tailscale = r
                self.expliquerAbsence()
            }
        }
    }

    @objc private func actionTailscale() {
        switch tailscale.etat {
        case .absent:
            if let u = URL(string: "https://tailscale.com/download/mac") { NSWorkspace.shared.open(u) }
        case .deconnecte, .approbation:  // la connexion au compte se fait dans Tailscale, jamais ici
            if let u = Tailscale.app() { NSWorkspace.shared.openApplication(at: u, configuration: NSWorkspace.OpenConfiguration(), completionHandler: nil) }
        default: lancerTailscale()
        }
    }

    private func expliquerAbsence() {
        let e = tailscale.etat
        var titre = "Le NAS ne répond pas"
        var detail = "Vérifie que l'ancien MacBook est allumé et que sa session est ouverte. La fenêtre se rouvrira toute seule dès son retour."
        var bouton = ""
        if activation {
            titre = "Connexion par Tailscale…"
            detail = "J'active Tailscale sur ce Mac, puis j'ouvre le NAS. Cela prend quelques secondes."
        } else if Reglages.parTailscale {
            switch e {
            case .absent: (titre, detail, bouton) = ("Tailscale n'est pas installé", "Ce NAS se joint par Tailscale. Installe-le sur ce Mac et connecte-toi avec le même compte.", "Télécharger Tailscale")
            case .ferme, .arrete: (titre, detail, bouton) = ("Tailscale est désactivé", "Ce NAS se joint par Tailscale. Active-le pour ouvrir le tableau de bord.", "Activer Tailscale")
            case .deconnecte: (titre, detail, bouton) = ("Connecte-toi à Tailscale", "Tailscale est déconnecté de ton compte. Ouvre-le depuis la barre des menus et connecte-toi avec le même compte que le NAS.", "Ouvrir Tailscale")
            case .approbation: (titre, detail, bouton) = ("Ce Mac attend ton accord", "Approuve ce Mac dans la console Tailscale.", "Ouvrir Tailscale")
            case .connecte: detail = "Tailscale est bien connecté sur ce Mac. " + detail
            case .demarrage, .inconnu: bouton = "Activer Tailscale"
            }
        }
        titreAbsence.stringValue = titre
        detailAbsence.stringValue = detail
        boutonTailscale.title = bouton
        boutonTailscale.isHidden = bouton.isEmpty
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if Reglages.adresse.isEmpty { if !flag { reglages.montrer() } } else {
            if !flag { montrerFenetre() }
            if !enLigne { activerSiBesoin() }
        }
        return true
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { false }

    // MARK: fenêtre principale

    private func construireFenetre() {
        fenetre = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1320, height: 860),
                           styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        fenetre.title = "Mon NAS"
        fenetre.isReleasedWhenClosed = false
        fenetre.minSize = NSSize(width: 420, height: 500)
        fenetre.appearance = NSAppearance(named: .aqua)
        let fond = NSColor(srgbRed: 0.945, green: 0.945, blue: 0.961, alpha: 1)
        fenetre.backgroundColor = fond
        fenetre.titlebarAppearsTransparent = true
        fenetre.center()
        fenetre.setFrameAutosaveName("principale")

        web = WKWebView(frame: .zero, configuration: WKWebViewConfiguration())
        web.navigationDelegate = self
        web.uiDelegate = self
        web.allowsBackForwardNavigationGestures = true
        web.underPageBackgroundColor = fond

        let icone = NSImageView(image: NSApp.applicationIconImage)
        icone.widthAnchor.constraint(equalToConstant: 88).isActive = true
        icone.heightAnchor.constraint(equalToConstant: 88).isActive = true
        titreAbsence.font = .systemFont(ofSize: 22, weight: .semibold)
        detailAbsence.alignment = .center
        detailAbsence.textColor = .secondaryLabelColor
        detailAbsence.widthAnchor.constraint(equalToConstant: 400).isActive = true
        boutonTailscale.target = self
        boutonTailscale.action = #selector(actionTailscale)
        let boutons = NSStackView(views: [boutonTailscale, NSButton(title: "Réglages", target: self, action: #selector(ouvrirReglages)),
                                          NSButton(title: "Réessayer", target: self, action: #selector(reessayer))])
        absence = NSStackView(views: [icone, titreAbsence, detailAbsence, boutons])
        absence.orientation = .vertical
        absence.spacing = 14
        absence.isHidden = true
        expliquerAbsence()

        let contenu = NSView()
        fenetre.contentView = contenu
        for v in [web as NSView, absence as NSView] {
            v.translatesAutoresizingMaskIntoConstraints = false
            contenu.addSubview(v)
        }
        NSLayoutConstraint.activate([
            web.topAnchor.constraint(equalTo: contenu.topAnchor), web.bottomAnchor.constraint(equalTo: contenu.bottomAnchor),
            web.leadingAnchor.constraint(equalTo: contenu.leadingAnchor), web.trailingAnchor.constraint(equalTo: contenu.trailingAnchor),
            absence.centerXAnchor.constraint(equalTo: contenu.centerXAnchor), absence.centerYAnchor.constraint(equalTo: contenu.centerYAnchor)])
    }

    private func montrerFenetre() {
        fenetre.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    private func verifier(_ fin: @escaping (Bool) -> Void = { _ in }) {
        let maison = Reglages.url(Reglages.adresse)
        guard maison != nil else { return fin(false) }
        Sonde.premiere([maison, Reglages.url(Reglages.dehors)].compactMap { $0 }) { trouvee in
            let ok = trouvee != nil
            self.enLigne = ok
            if let base = trouvee {
                let adresse = base == maison ? Reglages.adresse : Reglages.dehors
                if adresse != Reglages.active {  // passage à l'adresse de secours, ou retour
                    Reglages.active = adresse
                    self.charge = false
                }
                if !self.charge {
                    self.charge = true
                    self.web.load(URLRequest(url: base))
                }
            }
            // Si la page est déjà là, elle signale elle-même une coupure passagère.
            self.web.isHidden = !self.charge
            self.absence.isHidden = self.charge
            if !ok { self.lireTailscale() }
            self.actualiserVolume()
            fin(ok)
        }
    }

    private func actualiserVolume() {
        let (p, h) = (Reglages.partage, Reglages.hote)
        guard enLigne else { return }
        DispatchQueue.global().async {
            let v = Disque.leMien(partage: p, hote: h)
            DispatchQueue.main.async { self.volume = v }
        }
    }

    // MARK: disque

    private func connecter(ouvrir: Bool) {
        guard !montage, let url = Reglages.smb else { return }
        if Reglages.partage.isEmpty {  // le Finder propose alors la liste des disques
            if ouvrir { NSWorkspace.shared.open(url) }
            return
        }
        montage = true
        let (p, h) = (Reglages.partage, Reglages.hote)
        DispatchQueue.global().async {
            var v = Disque.leMien(partage: p, hote: h)
            var erreur: String?
            if v == nil {
                erreur = Disque.monter(url)
                v = Disque.leMien(partage: p, hote: h)
            }
            DispatchQueue.main.async { [v, erreur] in
                self.montage = false
                self.volume = v
                if let v = v {
                    if ouvrir { NSWorkspace.shared.open(v.dossier) }
                } else if let e = erreur, !e.isEmpty {
                    alerter("Le disque « \(p) » n'a pas pu être connecté",
                            "Vérifie dans les réglages le nom du disque et l'utilisateur, et sur l'ancien MacBook que le partage de fichiers est activé.\n\n" + e)
                }
            }
        }
    }

    @objc private func ouvrirDisque() { connecter(ouvrir: true) }

    @objc private func ejecter() {
        guard let v = volume else { return }
        DispatchQueue.global().async {
            var echec = false
            do { try NSWorkspace.shared.unmountAndEjectDevice(at: v.dossier) } catch { echec = true }
            DispatchQueue.main.async { [echec] in
                if echec { alerter("Le disque est encore utilisé", "Ferme les fichiers ouverts depuis « \(v.partage) », puis réessaie.") } else { self.volume = nil }
            }
        }
    }

    // MARK: menus

    @objc private func ouvrirTableau() { if Reglages.adresse.isEmpty { reglages.montrer() } else { montrerFenetre() } }
    @objc private func ouvrirReglages() { reglages.montrer() }
    @objc private func reessayer() { charge = false; verifier() }

    private func ajouter(_ menu: NSMenu, _ titre: String, _ action: Selector?, _ touche: String = "", cible: AnyObject? = nil) {
        let i = NSMenuItem(title: titre, action: action, keyEquivalent: touche)
        i.target = cible
        menu.addItem(i)
    }

    func menuNeedsUpdate(_ menu: NSMenu) {
        menu.removeAllItems()
        ajouter(menu, Reglages.adresse.isEmpty ? "NAS à configurer" : enLigne ? (Reglages.web?.scheme == "https" ? "NAS en ligne, accès chiffré" : "NAS en ligne") : "NAS injoignable", nil)
        if Reglages.parTailscale {
            ajouter(menu, activation ? "Tailscale : connexion en cours…" : Tailscale.texte(tailscale.etat), nil)
            if tailscale.etat == .connecte && !tailscale.appareils.isEmpty {
                let i = NSMenuItem(title: "Appareils", action: nil, keyEquivalent: "")
                let m = NSMenu(title: "Appareils")
                for a in tailscale.appareils { ajouter(m, (a.enLigne ? "● " : "○ ") + a.nom, nil) }
                i.submenu = m
                menu.addItem(i)
            } else if !activation && tailscale.etat != .connecte && tailscale.etat != .inconnu {
                ajouter(menu, tailscale.etat == .absent ? "Télécharger Tailscale" : [.deconnecte, .approbation].contains(tailscale.etat) ? "Ouvrir Tailscale" : "Activer Tailscale", #selector(actionTailscale), cible: self)
            }
            lireTailscale()
        }
        menu.addItem(NSMenuItem.separator())
        ajouter(menu, "Tableau de bord", #selector(ouvrirTableau), cible: self)
        ajouter(menu, volume == nil ? "Connecter le disque" : "Ouvrir le disque dans le Finder", #selector(ouvrirDisque), cible: self)
        if volume != nil { ajouter(menu, "Éjecter le disque", #selector(ejecter), cible: self) }
        menu.addItem(NSMenuItem.separator())
        ajouter(menu, "Réglages…", #selector(ouvrirReglages), cible: self)
        ajouter(menu, "Quitter Mon NAS", #selector(NSApplication.terminate(_:)))
        actualiserVolume()
    }

    private func construireMenu() {
        let barre = NSMenu()
        func sousMenu(_ titre: String, _ remplir: (NSMenu) -> Void) {
            let i = NSMenuItem(title: titre, action: nil, keyEquivalent: "")
            let m = NSMenu(title: titre)
            remplir(m)
            i.submenu = m
            barre.addItem(i)
        }
        sousMenu("Mon NAS") { m in
            ajouter(m, "Réglages…", #selector(ouvrirReglages), ",", cible: self)
            m.addItem(NSMenuItem.separator())
            ajouter(m, "Masquer Mon NAS", #selector(NSApplication.hide(_:)), "h")
            ajouter(m, "Quitter Mon NAS", #selector(NSApplication.terminate(_:)), "q")
        }
        sousMenu("Édition") { m in  // sans ces éléments, copier-coller ne marche pas dans la page
            ajouter(m, "Annuler", Selector(("undo:")), "z")
            ajouter(m, "Rétablir", Selector(("redo:")), "Z")
            m.addItem(NSMenuItem.separator())
            ajouter(m, "Couper", Selector(("cut:")), "x")
            ajouter(m, "Copier", Selector(("copy:")), "c")
            ajouter(m, "Coller", Selector(("paste:")), "v")
            ajouter(m, "Tout sélectionner", Selector(("selectAll:")), "a")
        }
        sousMenu("NAS") { m in
            ajouter(m, "Tableau de bord", #selector(ouvrirTableau), "1", cible: self)
            ajouter(m, "Ouvrir le disque dans le Finder", #selector(ouvrirDisque), "o", cible: self)
            ajouter(m, "Recharger la page", #selector(reessayer), "r", cible: self)
        }
        sousMenu("Fenêtre") { m in
            ajouter(m, "Fermer", Selector(("performClose:")), "w")
            ajouter(m, "Réduire", Selector(("performMiniaturize:")), "m")
        }
        NSApp.mainMenu = barre
    }

    // MARK: page web
    // Les noms @objc explicites garantissent l'appel quelle que soit la version du SDK.

    private func duNas(_ u: URL) -> Bool { u.scheme == Reglages.web?.scheme && u.host?.lowercased() == Reglages.hote.lowercased() && u.port == Reglages.web?.port }

    @objc(webView:decidePolicyForNavigationAction:decisionHandler:)
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let u = action.request.url else { return decisionHandler(.cancel) }
        if u.scheme == "smb" {
            connecter(ouvrir: true)
            return decisionHandler(.cancel)
        }
        if duNas(u) || u.scheme == "about" || u.scheme == "blob" {
            return decisionHandler(action.shouldPerformDownload ? .download : .allow)
        }
        if u.scheme == "http" || u.scheme == "https" { NSWorkspace.shared.open(u) }
        decisionHandler(.cancel)
    }

    @objc(webView:decidePolicyForNavigationResponse:decisionHandler:)
    func webView(_ webView: WKWebView, decidePolicyFor reponse: WKNavigationResponse, decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        let d = (reponse.response as? HTTPURLResponse)?.value(forHTTPHeaderField: "Content-Disposition") ?? ""
        decisionHandler(d.hasPrefix("attachment") || !reponse.canShowMIMEType ? .download : .allow)
    }

    @objc(webView:navigationAction:didBecomeDownload:)
    func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) { download.delegate = self }

    @objc(webView:navigationResponse:didBecomeDownload:)
    func webView(_ webView: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload) { download.delegate = self }

    @objc(webView:didFailProvisionalNavigation:withError:)
    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        let code = (error as NSError).code
        if code == NSURLErrorCancelled || code == 102 { return }  // 102 : devenu un téléchargement
        charge = false
        web.isHidden = true
        absence.isHidden = false
    }

    @objc(webViewWebContentProcessDidTerminate:)
    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) { reessayer() }

    @objc(webView:createWebViewWithConfiguration:forNavigationAction:windowFeatures:)
    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration, for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let u = action.request.url, u.scheme == "http" || u.scheme == "https" { NSWorkspace.shared.open(u) }
        return nil
    }

    @objc(webView:runOpenPanelWithParameters:initiatedByFrame:completionHandler:)
    func webView(_ webView: WKWebView, runOpenPanelWith parametres: WKOpenPanelParameters, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        let p = NSOpenPanel()
        p.allowsMultipleSelection = parametres.allowsMultipleSelection
        p.canChooseDirectories = false
        p.prompt = "Envoyer"
        p.beginSheetModal(for: fenetre) { r in completionHandler(r == .OK ? p.urls : nil) }
    }

    // MARK: téléchargements

    @objc(download:decideDestinationUsingResponse:suggestedFilename:completionHandler:)
    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse, suggestedFilename: String, completionHandler: @escaping (URL?) -> Void) {
        guard let dossier = FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask).first else { return completionHandler(nil) }
        let nom = suggestedFilename as NSString
        var cible = dossier.appendingPathComponent(suggestedFilename)
        var n = 2
        while FileManager.default.fileExists(atPath: cible.path) || destinations.values.contains(cible) {
            let ext = nom.pathExtension
            cible = dossier.appendingPathComponent(nom.deletingPathExtension + " (\(n))" + (ext.isEmpty ? "" : "." + ext))
            n += 1
        }
        destinations[ObjectIdentifier(download)] = cible
        completionHandler(cible)
    }

    @objc(downloadDidFinish:)
    func downloadDidFinish(_ download: WKDownload) {
        guard let u = destinations.removeValue(forKey: ObjectIdentifier(download)) else { return }
        // fait rebondir la pile Téléchargements du Dock
        DistributedNotificationCenter.default().post(name: Notification.Name("com.apple.DownloadFileFinished"), object: u.path)
    }

    @objc(download:didFailWithError:resumeData:)
    func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
        destinations.removeValue(forKey: ObjectIdentifier(download))
        alerter("Le téléchargement a échoué", error.localizedDescription)
    }
}

@main
struct Lancement {
    @MainActor static func main() {
        let application = NSApplication.shared
        let delegue = App()
        application.delegate = delegue  // référence faible : withExtendedLifetime garde l'objet en vie
        application.setActivationPolicy(.regular)
        withExtendedLifetime(delegue) { application.run() }
    }
}
