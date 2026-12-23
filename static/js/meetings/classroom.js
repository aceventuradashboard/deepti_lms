
import {
    Room,
    RoomEvent,
    Track,
} from "https://cdn.jsdelivr.net/npm/livekit-client@2.26.2/dist/livekit-client.esm.mjs";

(() => {
    "use strict";

    const config = window.CLASSROOM_CONFIG;

    if (!config?.tokenUrl) {
        console.error("Classroom configuration is missing.");
        return;
    }

    // DOM elements
    const videoGrid = document.getElementById("videoGrid");
    const localPlaceholder = document.getElementById("localPlaceholder");
    const remotePlaceholder = document.getElementById("remotePlaceholder");
    const stageMessage = document.getElementById("stageMessage");

    const connectionStatus = document.getElementById("connectionStatus");
    const connectionStatusText = document.getElementById("connectionStatusText");

    const micButton = document.getElementById("micButton");
    const cameraButton = document.getElementById("cameraButton");
    const screenButton = document.getElementById("screenButton");

    const leaveButton = document.getElementById("leaveClassButton");
    const leaveControlButton = document.getElementById("leaveControlButton");

    const chatPanel = document.getElementById("chatPanel");
    const chatToggleButton = document.getElementById("chatToggleButton");
    const closeChatButton = document.getElementById("closeChatButton");
    const expandChatButton = document.getElementById("expandChatButton");
    const chatForm = document.getElementById("chatForm");
    const chatInput = document.getElementById("chatInput");
    const chatMessages = document.getElementById("chatMessages");

    const toast = document.getElementById("classroomToast");

    let room = null;
    let connected = false;
    let leaving = false;
    let sessionStatusPoll = null;

    let micEnabled = false;
    let cameraEnabled = false;
    let screenEnabled = false;

    let toastTimeout = null;
    const endClassDialog = document.getElementById("endClassDialog");
    const endClassForm = document.getElementById("endClassForm");

    /*
     * Each participant can publish multiple video sources:
     * - Camera
     * - ScreenShare
     *
     * They must have separate tiles.
     */
    const videoTrackTiles = new Map();
    const audioElements = new Map();

    // -----------------------------------------
    // GENERAL UI HELPERS
    // -----------------------------------------

    function showToast(message) {
        toast.textContent = message;
        toast.classList.add("show");

        clearTimeout(toastTimeout);

        toastTimeout = setTimeout(() => {
            toast.classList.remove("show");
        }, 3000);
    }

    function setConnectionStatus(message, state = "") {
        connectionStatus.className = "connection-status";

        if (state) {
            connectionStatus.classList.add(state);
        }

        connectionStatusText.textContent = message;
    }

    function setStageMessage(message, visible = true) {
        stageMessage.textContent = message;
        stageMessage.classList.toggle("hidden", !visible);
    }

    function setControlsEnabled(enabled) {
        micButton.disabled = !enabled;
        cameraButton.disabled = !enabled;
        screenButton.disabled = !enabled;

        chatInput.disabled = !enabled;
        chatForm.querySelector("button").disabled = !enabled;
    }

    function updateMicButton() {
        const icon = micButton.querySelector("i");
        const label = micButton.querySelector("span");

        icon.className = micEnabled
            ? "bi bi-mic-fill"
            : "bi bi-mic-mute-fill";

        label.textContent = micEnabled ? "Mute" : "Unmute";
        micButton.classList.toggle("active", !micEnabled);
    }

    function updateCameraButton() {
        const icon = cameraButton.querySelector("i");
        const label = cameraButton.querySelector("span");

        icon.className = cameraEnabled
            ? "bi bi-camera-video-fill"
            : "bi bi-camera-video-off-fill";

        label.textContent = cameraEnabled ? "Camera off" : "Camera on";
        cameraButton.classList.toggle("active", !cameraEnabled);
    }

    function updateScreenButton() {
        screenButton.querySelector("span").textContent =
            screenEnabled ? "Stop sharing" : "Share screen";

        screenButton.querySelector("i").className =
            screenEnabled ? "bi bi-display-fill" : "bi bi-display";

        screenButton.classList.toggle("active", screenEnabled);
    }

    // -----------------------------------------
    // SESSION PARTICIPANT PRESENCE
    // -----------------------------------------

    let presenceJoined = false;
    let presenceLeaveSent = false;

    async function recordPresence(eventName, keepalive = false) {
        if (!config.presenceUrl) {
            console.error("Participant presence URL is missing from classroom configuration.");
            return false;
        }

        const body = new URLSearchParams({
            event: eventName,
            csrfmiddlewaretoken: config.csrfToken || "",
        });

        try {
            const response = await fetch(config.presenceUrl, {
                method: "POST",
                credentials: "same-origin",
                keepalive,
                headers: {
                    "X-CSRFToken": config.csrfToken || "",
                    "Content-Type": "application/x-www-form-urlencoded",
                    "X-Requested-With": "XMLHttpRequest",
                    "Accept": "application/json",
                },
                body: body.toString(),
            });
            const result = await response.json().catch(() => ({}));
            if (!response.ok || !result.success) {
                console.error("Participant presence was not saved:", response.status, result);
                return false;
            }
            return true;
        } catch (error) {
            console.error("Participant presence request failed:", error);
            return false;
        }
    }

    function recordPresenceOnPageExit() {
        if (!presenceJoined || presenceLeaveSent || !config.presenceUrl) return;

        presenceLeaveSent = true;
        const body = new URLSearchParams({
            event: "leave",
            csrfmiddlewaretoken: config.csrfToken || "",
        });

        // sendBeacon is designed for page teardown and keeps the request alive.
        if (navigator.sendBeacon) {
            navigator.sendBeacon(
                config.presenceUrl,
                new Blob([body.toString()], { type: "application/x-www-form-urlencoded" })
            );
        } else {
            fetch(config.presenceUrl, {
                method: "POST",
                credentials: "same-origin",
                keepalive: true,
                headers: {
                    "X-CSRFToken": config.csrfToken || "",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
                body: body.toString(),
            }).catch(error => console.warn("Could not submit page-exit presence:", error));
        }
    }

    // -----------------------------------------
    // VIDEO TRACK HELPERS
    // -----------------------------------------

    function normalizeMediaElements(result) {
        if (!result) return [];

        if (result instanceof HTMLElement) {
            return [result];
        }

        if (typeof result[Symbol.iterator] === "function") {
            return Array.from(result).filter(
                element => element instanceof HTMLElement
            );
        }

        return [];
    }

    function getParticipantIdentity(participant) {
        return participant?.identity || "unknown";
    }

    function getTrackSource(publication) {
        return publication?.source || Track.Source.Camera;
    }

    function getVideoKey(participant, publication) {
        const identity = getParticipantIdentity(participant);
        const source = getTrackSource(publication);

        return `${identity}:${source}`;
    }

    function createVideoTile(name, source, isLocal) {
        const tile = document.createElement("div");

        tile.className = source === Track.Source.ScreenShare
            ? "video-tile screen-share-tile"
            : `video-tile camera-tile ${isLocal ? "local-camera-tile" : "remote-camera-tile"}`;

        const label = document.createElement("span");
        label.className = "participant-label";

        if (source === Track.Source.ScreenShare) {
            label.textContent = `${name} - Screen sharing`;
        } else {
            label.textContent = isLocal ? `${name} (You)` : name;
        }

        tile.appendChild(label);

        return tile;
    }

    function attachVideoTrack(track, tile) {
        // LiveKit can raise more than one publication/track callback for the same
        // participant track. Keep exactly one video element in each tile.
        if (tile.querySelector("video.classroom-video")) return;

        const attachedElements = normalizeMediaElements(track.attach());

        attachedElements.forEach(video => {
            video.autoplay = true;
            video.playsInline = true;
            video.muted = true;
            video.classList.add("classroom-video");

            // Do not remove other video elements from this tile.
            tile.insertBefore(video, tile.firstChild);

            video.play().catch(error => {
                console.warn("Video autoplay was blocked:", error);
            });
        });
    }

    function showVideoTrack(track, participant, publication, isLocal = false) {
        if (!track || track.kind !== Track.Kind.Video) return;

        const key = getVideoKey(participant, publication);

        let tile = videoTrackTiles.get(key);

        if (!tile) {
            const source = getTrackSource(publication);
            const name = participant?.name || "Participant";

            tile = createVideoTile(name, source, isLocal);

            videoTrackTiles.set(key, tile);
            videoGrid.appendChild(tile);
        }

        attachVideoTrack(track, tile);

        if (isLocal && getTrackSource(publication) === Track.Source.Camera) {
            localPlaceholder.classList.add("hidden");
        }

        if (!isLocal && getTrackSource(publication) === Track.Source.Camera) {
            remotePlaceholder.classList.add("hidden");
        }

        updateVideoGridState();
    }

    function removeVideoTrack(track, participant, publication) {
        const key = getVideoKey(participant, publication);
        const tile = videoTrackTiles.get(key);

        if (track) {
            track.detach().forEach(element => {
                element.pause?.();
                element.srcObject = null;
                element.remove();
            });
        }

        if (tile) {
            tile.remove();
            videoTrackTiles.delete(key);
        }

        updateVideoGridState();
    }

    function updateVideoGridState() {
        let localCameraFound = false;
        let remoteCameraFound = false;

        for (const key of videoTrackTiles.keys()) {
            const parts = key.split(":");
            const identity = parts[0];
            const source = parts.slice(1).join(":");

            if (source !== Track.Source.Camera) continue;

            if (
                room &&
                identity === room.localParticipant.identity
            ) {
                localCameraFound = true;
            } else {
                remoteCameraFound = true;
            }
        }

        localPlaceholder.classList.toggle(
            "hidden",
            localCameraFound
        );

        remotePlaceholder.classList.toggle(
            "hidden",
            remoteCameraFound
        );
    }

    function clearAllVideoTiles() {
        videoTrackTiles.forEach(tile => {
            tile.querySelectorAll("video").forEach(video => {
                video.pause();
                video.srcObject = null;
                video.remove();
            });

            tile.remove();
        });

        videoTrackTiles.clear();
        updateVideoGridState();
    }

    // -----------------------------------------
    // AUDIO
    // -----------------------------------------

    function attachRemoteAudio(track, participant) {
        const identity = getParticipantIdentity(participant);

        const attachedElements = normalizeMediaElements(track.attach());

        attachedElements.forEach(audio => {
            audio.autoplay = true;
            audio.classList.add("classroom-audio");

            document.body.appendChild(audio);

            if (!audioElements.has(identity)) {
                audioElements.set(identity, new Set());
            }

            audioElements.get(identity).add(audio);

            audio.play().catch(error => {
                console.warn("Audio autoplay was blocked:", error);
                showToast("Click the page to enable participant audio.");
            });
        });
    }

    function removeRemoteAudio(track, participant) {
        const identity = getParticipantIdentity(participant);

        track.detach().forEach(element => {
            element.pause?.();
            element.srcObject = null;
            element.remove();
        });

        const elements = audioElements.get(identity);

        if (elements) {
            elements.forEach(element => {
                if (!element.isConnected) {
                    elements.delete(element);
                }
            });

            if (elements.size === 0) {
                audioElements.delete(identity);
            }
        }
    }

    function removeParticipantMedia(participant) {
        const identity = getParticipantIdentity(participant);

        for (const [key, tile] of videoTrackTiles.entries()) {
            if (key.startsWith(`${identity}:`)) {
                tile.remove();
                videoTrackTiles.delete(key);
            }
        }

        const elements = audioElements.get(identity);

        if (elements) {
            elements.forEach(element => {
                element.pause?.();
                element.srcObject = null;
                element.remove();
            });

            audioElements.delete(identity);
        }

        updateVideoGridState();
    }

    // -----------------------------------------
    // CHAT
    // -----------------------------------------

    function addChatMessage(
        message,
        sender,
        own = false,
        sentAt = new Date()
    ) {
        document.getElementById("chatEmpty")?.remove();

        const item = document.createElement("div");
        item.className = `chat-message${own ? " own" : ""}`;

        const author = document.createElement("div");
        author.className = "chat-message-author";
        author.textContent = sender;

        const content = document.createElement("div");
        content.className = "chat-message-content";
        content.textContent = message;

        const time = document.createElement("div");
        time.className = "chat-message-author";

        const date = new Date(sentAt);

        time.textContent = Number.isNaN(date.getTime())
            ? ""
            : date.toLocaleTimeString([], {
                hour: "2-digit",
                minute: "2-digit",
            });

        item.append(author, content, time);

        chatMessages.appendChild(item);
        chatMessages.scrollTop = chatMessages.scrollHeight;
    }

    function decodeChatPayload(payload) {
        try {
            return JSON.parse(new TextDecoder().decode(payload));
        } catch (error) {
            console.error("Unable to decode chat message:", error);
            return null;
        }
    }

    async function sendChatMessage(event) {
        event.preventDefault();

        if (!connected || !room) return;

        const message = chatInput.value.trim();

        if (!message) return;

        const payload = {
            type: "chat",
            message,
            sent_at: new Date().toISOString(),
        };

        try {
            await room.localParticipant.publishData(
                new TextEncoder().encode(JSON.stringify(payload)),
                {
                    reliable: true,
                    topic: "lms-chat",
                }
            );

            addChatMessage(
                message,
                room.localParticipant.name || "You",
                true
            );

            chatInput.value = "";
            autoResizeChatInput();
        } catch (error) {
            console.error("Chat message failed:", error);
            showToast("Unable to send message.");
        }
    }

    // -----------------------------------------
    // EXISTING PARTICIPANT TRACKS
    // -----------------------------------------

    function renderExistingParticipant(participant) {
        participant.trackPublications.forEach(publication => {
            if (!publication.track) return;

            if (publication.kind === Track.Kind.Video) {
                showVideoTrack(
                    publication.track,
                    participant,
                    publication,
                    false
                );
            }

            if (publication.kind === Track.Kind.Audio) {
                attachRemoteAudio(
                    publication.track,
                    participant
                );
            }
        });
    }

    // -----------------------------------------
    // LIVEKIT EVENTS
    // -----------------------------------------

    function registerRoomEvents() {
        room.on(
            RoomEvent.TrackSubscribed,
            (track, publication, participant) => {
                if (track.kind === Track.Kind.Video) {
                    showVideoTrack(
                        track,
                        participant,
                        publication,
                        false
                    );
                }

                if (track.kind === Track.Kind.Audio) {
                    attachRemoteAudio(track, participant);
                }
            }
        );

        room.on(
            RoomEvent.TrackUnsubscribed,
            (track, publication, participant) => {
                if (track.kind === Track.Kind.Video) {
                    removeVideoTrack(
                        track,
                        participant,
                        publication
                    );
                }

                if (track.kind === Track.Kind.Audio) {
                    removeRemoteAudio(track, participant);
                }
            }
        );

        room.on(RoomEvent.ParticipantConnected, participant => {
            showToast(
                `${participant.name || "Participant"} joined the classroom.`
            );

            renderExistingParticipant(participant);
        });

        room.on(RoomEvent.ParticipantDisconnected, participant => {
            removeParticipantMedia(participant);

            showToast(
                `${participant.name || "Participant"} left the classroom.`
            );
        });

        room.on(
            RoomEvent.DataReceived,
            (payload, participant, kind, topic) => {
                if (topic !== "lms-chat") return;

                const data = decodeChatPayload(payload);

                if (
                    !data ||
                    data.type !== "chat" ||
                    typeof data.message !== "string"
                ) {
                    return;
                }

                addChatMessage(
                    data.message,
                    participant?.name || "Participant",
                    false,
                    data.sent_at || new Date()
                );
            }
        );

        room.on(RoomEvent.LocalTrackPublished, publication => {
            if (
                publication.kind === Track.Kind.Video &&
                publication.track
            ) {
                showVideoTrack(
                    publication.track,
                    room.localParticipant,
                    publication,
                    true
                );
            }
        });

        room.on(RoomEvent.LocalTrackUnpublished, publication => {
            if (
                publication.kind === Track.Kind.Video &&
                publication.track
            ) {
                removeVideoTrack(
                    publication.track,
                    room.localParticipant,
                    publication
                );
            }

            if (publication.source === Track.Source.Camera) {
                cameraEnabled = false;
                updateCameraButton();
            }

            if (publication.source === Track.Source.ScreenShare) {
                screenEnabled = false;
                updateScreenButton();
            }
        });

        room.on(RoomEvent.Disconnected, () => {
            connected = false;
            if (presenceJoined && !presenceLeaveSent) {
                presenceLeaveSent = true;
                recordPresence("leave");
            }

            setConnectionStatus("Disconnected", "disconnected");
            setControlsEnabled(false);

            setStageMessage(
                "You have been disconnected from the classroom."
            );
        });

        room.on(RoomEvent.ConnectionQualityChanged, quality => {
            if (String(quality).toLowerCase().includes("poor")) {
                showToast("Your connection quality is poor.");
            }
        });
    }

    // -----------------------------------------
    // INITIALIZE LOCAL MEDIA
    // -----------------------------------------

    async function initializeLocalMedia() {
        try {
            await room.localParticipant.setMicrophoneEnabled(true);
            micEnabled = true;
        } catch (error) {
            micEnabled = false;
            console.error("Microphone initialization failed:", error);
            showToast("Microphone unavailable. Check browser permissions.");
        }

        updateMicButton();

        try {
            await room.localParticipant.setCameraEnabled(true);
            cameraEnabled = true;

            const publication =
                room.localParticipant.getTrackPublication(
                    Track.Source.Camera
                );

            if (publication?.track) {
                showVideoTrack(
                    publication.track,
                    room.localParticipant,
                    publication,
                    true
                );
            }
        } catch (error) {
            cameraEnabled = false;
            console.error("Camera initialization failed:", error);
            showToast("Camera unavailable. Check browser permissions.");
        }

        updateCameraButton();
    }

    function openTeacherEndFlow() {
        if (!endClassDialog) { leaveClassroom(); return; }
        endClassDialog.showModal();
    }

    async function submitAttendanceAndEndClass(event) {
        event.preventDefault();
        const selected = endClassForm.querySelector('input[name="attendance_status"]:checked');
        const error = document.getElementById("attendanceError");
        const button = document.getElementById("confirmEndClassButton");
        if (!selected) { error.textContent = "Select Present or Absent before continuing."; return; }
        button.disabled = true;
        button.textContent = "Saving...";
        error.textContent = "";
        try {
            const body = new URLSearchParams({ status: selected.value, notes: document.getElementById("attendanceNotes").value });
            const response = await fetch(config.completeUrl, {
                method: "POST", credentials: "same-origin",
                headers: { "X-CSRFToken": config.csrfToken, "Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json" },
                body: body.toString()
            });
            const result = await response.json();
            if (!response.ok || !result.success) throw new Error(result.message || "Could not confirm attendance.");
            leaving = true;
            if (room) await room.disconnect();
            connected = false;
            window.location.href = result.redirect_url || "/";
        } catch (err) {
            error.textContent = err.message;
            button.disabled = false;
            button.textContent = "Confirm attendance and end class";
        }
    }

    async function handleTeacherEndedClass(redirectUrl) {
        if (leaving) return;
        leaving = true;
        if (sessionStatusPoll) {
            clearInterval(sessionStatusPoll);
            sessionStatusPoll = null;
        }
        setControlsEnabled(false);
        setConnectionStatus("Class ended by teacher", "disconnected");
        setStageMessage("The teacher has ended this class. Returning to your dashboard...");

        if (presenceJoined && !presenceLeaveSent) {
            const saved = await recordPresence("leave");
            if (saved) presenceLeaveSent = true;
        }
        if (room) {
            try { await room.disconnect(); }
            catch (error) { console.warn("Classroom disconnect:", error); }
        }
        connected = false;
        clearAllVideoTiles();
        window.location.replace(redirectUrl || "/parent-portal/");
    }

    async function checkClassSessionStatus() {
        if (leaving || !config.sessionStatusUrl) return;
        try {
            const response = await fetch(config.sessionStatusUrl, {
                credentials: "same-origin",
                headers: { "Accept": "application/json" },
                cache: "no-store",
            });
            if (!response.ok) return;
            const data = await response.json();
            if (data.success && data.ended) {
                await handleTeacherEndedClass(data.redirect_url);
            }
        } catch (error) {
            // Temporary polling/network failures should not eject a student.
            console.debug("Could not refresh classroom status:", error);
        }
    }

    // -----------------------------------------
    // JOIN CLASSROOM
    // -----------------------------------------

    async function joinClassroom() {
        setConnectionStatus("Authorizing...");
        setStageMessage("Checking your classroom access...");
        setControlsEnabled(false);

        try {
            const response = await fetch(config.tokenUrl, {
                method: "POST",
                credentials: "same-origin",
                headers: {
                    "X-CSRFToken": config.csrfToken,
                    "X-Requested-With": "XMLHttpRequest",
                    "Accept": "application/json",
                },
            });

            const credentials = await response.json();

            if (!response.ok || !credentials.success) {
                throw new Error(
                    credentials.message || "Classroom access denied."
                );
            }

            if (!credentials.server_url || !credentials.token) {
                throw new Error(
                    "LiveKit connection details are missing."
                );
            }

            room = new Room({
                adaptiveStream: true,
                dynacast: true,
            });

            registerRoomEvents();

            setConnectionStatus("Connecting...");
            setStageMessage("Connecting to LiveKit...");

            await room.connect(
                credentials.server_url,
                credentials.token
            );

            connected = true;
            presenceLeaveSent = false;
            presenceJoined = await recordPresence("join");
            if (!config.isTeacher && !config.isAdmin) {
                if (sessionStatusPoll) clearInterval(sessionStatusPoll);
                sessionStatusPoll = setInterval(checkClassSessionStatus, 2000);
                checkClassSessionStatus();
            }
            if (!presenceJoined) {
                showToast("Connected, but attendance entry could not be saved. Please notify the administrator.");
            }

            setConnectionStatus("Connected", "connected");
            setStageMessage("", false);

            setControlsEnabled(true);

            await initializeLocalMedia();

            room.remoteParticipants.forEach(participant => {
                renderExistingParticipant(participant);
            });

            updateScreenButton();

            showToast("You have joined the classroom.");

        } catch (error) {
            console.error("Classroom connection failed:", error);

            connected = false;

            setConnectionStatus("Connection failed", "disconnected");

            setStageMessage(
                error.message || "Unable to join the classroom."
            );

            setControlsEnabled(false);

            showToast(
                error.message || "Unable to join the classroom."
            );
        }
    }

    // -----------------------------------------
    // MICROPHONE
    // -----------------------------------------

    async function toggleMicrophone() {
        if (!connected || !room) return;

        try {
            const nextState = !micEnabled;

            await room.localParticipant.setMicrophoneEnabled(nextState);

            micEnabled = nextState;
            updateMicButton();

        } catch (error) {
            console.error("Microphone toggle failed:", error);
            showToast("Unable to change microphone setting.");
        }
    }

    // -----------------------------------------
    // CAMERA
    // -----------------------------------------

    async function toggleCamera() {
        if (!connected || !room) return;

        try {
            const nextState = !cameraEnabled;

            await room.localParticipant.setCameraEnabled(nextState);

            cameraEnabled = nextState;

            if (cameraEnabled) {
                const publication =
                    room.localParticipant.getTrackPublication(
                        Track.Source.Camera
                    );

                if (publication?.track) {
                    showVideoTrack(
                        publication.track,
                        room.localParticipant,
                        publication,
                        true
                    );
                }
            }

            updateCameraButton();

        } catch (error) {
            console.error("Camera toggle failed:", error);
            showToast("Unable to change camera setting.");
        }
    }

    // -----------------------------------------
    // SCREEN SHARING
    // -----------------------------------------

    async function toggleScreenShare() {
        if (!connected || !room) return;

        try {
            if (screenEnabled) {
                await room.localParticipant.setScreenShareEnabled(false);
                screenEnabled = false;
            } else {
                await room.localParticipant.setScreenShareEnabled(true);
                screenEnabled = true;
            }

            updateScreenButton();

        } catch (error) {
            console.error("Screen sharing failed:", error);

            screenEnabled = false;
            updateScreenButton();

            showToast(
                error.message || "Screen sharing could not be started."
            );
        }
    }

    // -----------------------------------------
    // LEAVE CLASSROOM
    // -----------------------------------------

    async function leaveClassroom() {
        if (config.isTeacher) { openTeacherEndFlow(); return; }
        if (leaving) return;
        leaving = true;
        if (sessionStatusPoll) { clearInterval(sessionStatusPoll); sessionStatusPoll = null; }
        setControlsEnabled(false);
        if (presenceJoined && !presenceLeaveSent) {
            const saved = await recordPresence("leave");
            if (saved) presenceLeaveSent = true;
        }
        if (room) { try { await room.disconnect(); } catch (error) { console.error("Error disconnecting:", error); } }
        connected = false;
        clearAllVideoTiles();
        setConnectionStatus("You left the classroom", "disconnected");
        setStageMessage("You have left the classroom.");
        window.location.href = "/";
    }

    // -----------------------------------------
    // CHAT PANEL
    // -----------------------------------------

    function setChatHidden(hidden) {
        chatPanel.classList.toggle("chat-hidden", hidden);
        chatPanel.classList.remove("chat-expanded");
        document.querySelector(".classroom-main")?.classList.toggle("chat-is-hidden", hidden);
        chatToggleButton?.classList.toggle("active", !hidden);
        updateChatExpandButton();
        requestAnimationFrame(() => window.dispatchEvent(new Event("resize")));
    }

    function toggleChat() {
        setChatHidden(!chatPanel.classList.contains("chat-hidden"));
    }

    function toggleChatExpanded() {
        if (chatPanel.classList.contains("chat-hidden")) {
            setChatHidden(false);
        }
        chatPanel.classList.toggle("chat-expanded");
        updateChatExpandButton();
        requestAnimationFrame(() => window.dispatchEvent(new Event("resize")));
    }

    function updateChatExpandButton() {
        const expanded = chatPanel.classList.contains("chat-expanded");
        const icon = expandChatButton?.querySelector("i");
        if (icon) icon.className = expanded
            ? "bi bi-arrows-angle-contract"
            : "bi bi-arrows-angle-expand";
        expandChatButton?.setAttribute("aria-label", expanded ? "Restore chat size" : "Expand chat");
        expandChatButton?.setAttribute("title", expanded ? "Restore chat size" : "Expand chat");
    }

    function autoResizeChatInput() {
        chatInput.style.height = "auto";
        chatInput.style.height = `${Math.min(chatInput.scrollHeight, 144)}px`;
    }

    // -----------------------------------------
    // EVENT LISTENERS
    // -----------------------------------------

    micButton.addEventListener("click", toggleMicrophone);
    cameraButton.addEventListener("click", toggleCamera);
    screenButton.addEventListener("click", toggleScreenShare);

    leaveButton.addEventListener("click", leaveClassroom);
    leaveControlButton.addEventListener("click", leaveClassroom);
    if (endClassDialog) {
        document.getElementById("stayInClassButton").addEventListener("click", () => endClassDialog.close());
        document.getElementById("proceedAttendanceButton").addEventListener("click", async () => {
            document.getElementById("attendanceConfirmation").hidden = false;
            document.getElementById("proceedAttendanceButton").hidden = true;
            document.getElementById("stayInClassButton").hidden = true;
            try {
                const response = await fetch(config.participantSummaryUrl, { credentials: "same-origin" });
                const data = await response.json();
                if (data.success) {
                    const teacher = data.participants.teacher || {};
                    const student = data.participants.student || {};
                    document.getElementById("teacherTimeIn").textContent = teacher.time_in || "Not recorded";
                    document.getElementById("teacherTimeOut").textContent = "Captured on confirmation";
                    document.getElementById("studentTimeIn").textContent = student.time_in || "Not joined";
                    document.getElementById("studentTimeOut").textContent = student.time_out || "Not recorded / still connected";
                }
            } catch (error) { console.warn("Could not load participant times", error); }
        });
        endClassDialog.addEventListener("cancel", event => event.preventDefault());
        endClassForm.addEventListener("cancel", event => event.preventDefault());
        endClassForm.addEventListener("submit", submitAttendanceAndEndClass);
        endClassForm.querySelectorAll('input[name="attendance_status"]').forEach(input => {
            input.addEventListener("change", () => { document.getElementById("confirmEndClassButton").disabled = false; });
        });
    }

    chatToggleButton.addEventListener("click", toggleChat);
    closeChatButton.addEventListener("click", toggleChat);
    expandChatButton?.addEventListener("click", toggleChatExpanded);

    chatInput.addEventListener("input", autoResizeChatInput);
    chatInput.addEventListener("keydown", event => {
        if (event.key === "Enter" && !event.shiftKey) {
            event.preventDefault();
            if (!chatForm.querySelector("button").disabled) chatForm.requestSubmit();
        }
    });

    chatForm.addEventListener("submit", sendChatMessage);

    window.addEventListener("pagehide", recordPresenceOnPageExit);

    window.addEventListener("beforeunload", event => {
        if (config.isTeacher && connected && !leaving) {
            event.preventDefault();
            event.returnValue = "Attendance must be confirmed before leaving this class.";
        }
    });

    // Initial UI state
    updateMicButton();
    updateCameraButton();
    updateScreenButton();

    joinClassroom();

})();
