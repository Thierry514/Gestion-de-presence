/* ============================================================
   Scanner de QR Code - Pointage des employés
   Utilise la librairie html5-qrcode pour accéder à la caméra
   et décoder le QR code, puis envoie le résultat au backend
   Flask via l'API /api/scan.
   ============================================================ */

const resultBox = document.getElementById('result-box');
const resultIcon = document.getElementById('result-icon');
const resultTitle = document.getElementById('result-title');
const resultMessage = document.getElementById('result-message');
const sessionLog = document.getElementById('session-log');

let isProcessing = false;          // évite les envois multiples pour le même scan
const COOLDOWN_MS = 3000;           // délai avant de pouvoir re-scanner

function showResult(success, title, message) {
    resultBox.classList.remove('d-none', 'success', 'error');
    resultBox.classList.add(success ? 'success' : 'error');

    resultIcon.className = success
        ? 'bi bi-check-circle-fill fs-1 text-success'
        : 'bi bi-x-circle-fill fs-1 text-danger';

    resultTitle.textContent = title;
    resultMessage.textContent = message;
}

function addToLog(success, message) {
    // Supprime le message "Aucun scan pour le moment." si présent
    const placeholder = sessionLog.querySelector('.text-muted.text-center');
    if (placeholder) placeholder.remove();

    const li = document.createElement('li');
    li.className = 'list-group-item d-flex justify-content-between align-items-center';

    const time = new Date().toLocaleTimeString('fr-FR');
    li.innerHTML = `
        <span><i class="bi ${success ? 'bi-check-circle text-success' : 'bi-x-circle text-danger'}"></i> ${message}</span>
        <span class="badge bg-light text-dark">${time}</span>
    `;

    sessionLog.prepend(li);
}

async function onScanSuccess(decodedText) {
    if (isProcessing) return;
    isProcessing = true;

    try {
        const response = await fetch('/api/scan', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ token: decodedText })
        });

        const data = await response.json();

        if (data.success) {
            const title = data.action === 'arrivee' ? 'Arrivée enregistrée' : 'Départ enregistré';
            showResult(true, title, data.message);
        } else {
            showResult(false, 'Erreur', data.message);
        }

        addToLog(data.success, data.message);

    } catch (err) {
        showResult(false, 'Erreur réseau', "Impossible de contacter le serveur.");
        addToLog(false, "Erreur réseau lors du scan.");
    }

    // Pause avant de pouvoir scanner à nouveau (évite les doublons)
    setTimeout(() => { isProcessing = false; }, COOLDOWN_MS);
}

function onScanFailure(error) {
    // Appelé en continu quand aucun QR code n'est détecté : on ignore.
}

// Initialisation du scanner caméra
const html5QrCode = new Html5Qrcode("reader");

const config = {
    fps: 10,
    qrbox: { width: 250, height: 250 }
};

// Démarre la caméra (privilégie la caméra arrière sur mobile)
Html5Qrcode.getCameras().then(devices => {
    if (devices && devices.length) {
        html5QrCode.start(
            { facingMode: "environment" },
            config,
            onScanSuccess,
            onScanFailure
        ).catch(err => {
            showResult(false, 'Erreur caméra', "Impossible de démarrer la caméra : " + err);
        });
    } else {
        showResult(false, 'Aucune caméra', "Aucune caméra détectée sur cet appareil.");
    }
}).catch(err => {
    showResult(false, 'Erreur caméra', "Accès à la caméra refusé ou indisponible : " + err);
});
