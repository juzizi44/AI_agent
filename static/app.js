// SuperBizAgent frontend app (recovered)
class SuperBizAgentApp {
    constructor() {
        this.apiBaseUrl = 'http://localhost:9900/api';
        this.currentMode = 'quick';
        this.sessionId = this.generateSessionId();
        this.isStreaming = false;
        this.currentChatHistory = [];
        this.chatHistories = this.loadChatHistories();
        this.isCurrentChatFromHistory = false;

        this.initializeElements();
        this.initMarkdown();
        this.bindEvents();
        this.updateUI();
        this.renderChatHistory();
        this.checkAndSetCentered();
    }

    initializeElements() {
        this.newChatBtn = document.getElementById('newChatBtn');
        this.messageInput = document.getElementById('messageInput');
        this.sendButton = document.getElementById('sendButton');
        this.toolsBtn = document.getElementById('toolsBtn');
        this.toolsMenu = document.getElementById('toolsMenu');
        this.uploadFileItem = document.getElementById('uploadFileItem');
        this.modeSelectorBtn = document.getElementById('modeSelectorBtn');
        this.modeDropdown = document.getElementById('modeDropdown');
        this.currentModeText = document.getElementById('currentModeText');
        this.fileInput = document.getElementById('fileInput');

        this.chatMessages = document.getElementById('chatMessages');
        this.chatHistoryList = document.getElementById('chatHistoryList');
        this.chatContainer = document.querySelector('.chat-container');
        this.welcomeGreeting = document.getElementById('welcomeGreeting');
        this.loadingOverlay = document.getElementById('loadingOverlay');
    }

    initMarkdown() {
        if (typeof marked !== 'undefined') {
            marked.setOptions({ breaks: true, gfm: true, headerIds: false, mangle: false });
        }
    }

    bindEvents() {
        if (this.newChatBtn) this.newChatBtn.addEventListener('click', () => this.newChat());
        if (this.sendButton) this.sendButton.addEventListener('click', () => this.sendMessage());
        if (this.messageInput) {
            this.messageInput.addEventListener('keypress', (e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault();
                    this.sendMessage();
                }
            });
        }

        if (this.modeSelectorBtn) {
            this.modeSelectorBtn.addEventListener('click', (e) => {
                e.stopPropagation();
                const wrapper = this.modeSelectorBtn.closest('.mode-selector-wrapper');
                if (wrapper) wrapper.classList.toggle('active');
            });
        }

        document.querySelectorAll('.dropdown-item').forEach((item) => {
            item.addEventListener('click', () => {
                const mode = item.getAttribute('data-mode');
                this.selectMode(mode || 'quick');
                const wrapper = this.modeSelectorBtn
                    ? this.modeSelectorBtn.closest('.mode-selector-wrapper')
                    : null;
                if (wrapper) wrapper.classList.remove('active');
            });
        });

        if (this.toolsBtn) {
            this.toolsBtn.addEventListener('click', (e) => {
                e.stopPropagation();
                const wrapper = this.toolsBtn.closest('.tools-btn-wrapper');
                if (wrapper) wrapper.classList.toggle('active');
            });
        }

        if (this.uploadFileItem) {
            this.uploadFileItem.addEventListener('click', () => {
                if (this.fileInput) this.fileInput.click();
                const wrapper = this.toolsBtn ? this.toolsBtn.closest('.tools-btn-wrapper') : null;
                if (wrapper) wrapper.classList.remove('active');
            });
        }

        if (this.fileInput) {
            this.fileInput.addEventListener('change', (e) => this.handleFileSelect(e));
        }

        document.addEventListener('click', (e) => {
            if (this.modeSelectorBtn && this.modeDropdown && !this.modeSelectorBtn.contains(e.target) && !this.modeDropdown.contains(e.target)) {
                const wrapper = this.modeSelectorBtn.closest('.mode-selector-wrapper');
                if (wrapper) wrapper.classList.remove('active');
            }
            if (this.toolsBtn && this.toolsMenu && !this.toolsBtn.contains(e.target) && !this.toolsMenu.contains(e.target)) {
                const wrapper = this.toolsBtn.closest('.tools-btn-wrapper');
                if (wrapper) wrapper.classList.remove('active');
            }
        });
    }

    generateSessionId() {
        return `session-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    }

    selectMode(mode) {
        if (this.isStreaming) {
            this.showNotification('请等待当前对话完成后再切换模式', 'warning');
            return;
        }
        this.currentMode = mode;
        this.updateUI();
    }

    updateUI() {
        if (this.currentModeText) {
            this.currentModeText.textContent = this.currentMode === 'stream' ? '流式' : '快速';
        }
        document.querySelectorAll('.dropdown-item').forEach((item) => {
            const mode = item.getAttribute('data-mode');
            item.classList.toggle('active', mode === this.currentMode);
        });
        if (this.sendButton) this.sendButton.disabled = this.isStreaming;
        if (this.messageInput) this.messageInput.disabled = this.isStreaming;
    }

    checkAndSetCentered() {
        if (!this.chatContainer || !this.chatMessages || !this.welcomeGreeting) return;
        const hasMessages = this.chatMessages.children.length > 0;
        this.welcomeGreeting.style.display = hasMessages ? 'none' : 'block';
    }

    loadChatHistories() {
        try {
            const raw = localStorage.getItem('chatHistories');
            return raw ? JSON.parse(raw) : [];
        } catch {
            return [];
        }
    }

    saveChatHistories() {
        localStorage.setItem('chatHistories', JSON.stringify(this.chatHistories));
    }

    saveCurrentChat() {
        if (!this.currentChatHistory.length) return;
        const firstUser = this.currentChatHistory.find((m) => m.type === 'user');
        const title = firstUser ? (firstUser.content.slice(0, 30) + (firstUser.content.length > 30 ? '...' : '')) : '新对话';

        const existingIndex = this.chatHistories.findIndex((h) => h.id === this.sessionId);
        if (existingIndex >= 0) {
            this.chatHistories[existingIndex].messages = [...this.currentChatHistory];
            this.chatHistories[existingIndex].updatedAt = new Date().toISOString();
            this.chatHistories[existingIndex].title = title;
        } else {
            this.chatHistories.unshift({
                id: this.sessionId,
                title,
                messages: [...this.currentChatHistory],
                createdAt: new Date().toISOString(),
                updatedAt: new Date().toISOString(),
            });
            this.chatHistories = this.chatHistories.slice(0, 50);
        }

        this.saveChatHistories();
        this.renderChatHistory();
    }

    renderChatHistory() {
        if (!this.chatHistoryList) return;
        this.chatHistoryList.innerHTML = '';
        this.chatHistories.forEach((history) => {
            const item = document.createElement('div');
            item.className = 'history-item';
            item.innerHTML = `
                <div class="history-item-content"><span class="history-item-title">${this.escapeHtml(history.title || '新对话')}</span></div>
                <button class="history-item-delete" title="删除">
                    <svg viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg"><path d="M18 6L6 18M6 6L18 18" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>
                </button>
            `;
            item.addEventListener('click', (e) => {
                if (e.target.closest('.history-item-delete')) return;
                this.loadChatHistory(history.id);
            });
            item.querySelector('.history-item-delete').addEventListener('click', (e) => {
                e.stopPropagation();
                this.deleteChatHistory(history.id);
            });
            this.chatHistoryList.appendChild(item);
        });
    }

    async loadChatHistory(historyId) {
        const local = this.chatHistories.find((h) => h.id === historyId);
        if (!local) return;

        this.saveCurrentChat();
        this.sessionId = historyId;
        this.currentChatHistory = [];
        this.chatMessages.innerHTML = '';
        this.isCurrentChatFromHistory = true;

        try {
            const res = await fetch(`/api/chat/session/${historyId}`);
            if (res.ok) {
                const data = await res.json();
                const history = Array.isArray(data.history) ? data.history : [];
                if (history.length) {
                    history.forEach((m) => {
                        const type = m.role === 'user' ? 'user' : 'assistant';
                        this.addMessage(type, m.content || '', false, false);
                    });
                    this.currentChatHistory = history.map((m) => ({
                        type: m.role === 'user' ? 'user' : 'assistant',
                        content: m.content || '',
                        timestamp: m.timestamp || new Date().toISOString(),
                    }));
                } else {
                    local.messages.forEach((m) => this.addMessage(m.type, m.content, false, false));
                    this.currentChatHistory = [...local.messages];
                }
            } else {
                local.messages.forEach((m) => this.addMessage(m.type, m.content, false, false));
                this.currentChatHistory = [...local.messages];
            }
        } catch {
            local.messages.forEach((m) => this.addMessage(m.type, m.content, false, false));
            this.currentChatHistory = [...local.messages];
        }

        this.checkAndSetCentered();
    }

    deleteChatHistory(historyId) {
        this.chatHistories = this.chatHistories.filter((h) => h.id !== historyId);
        this.saveChatHistories();
        this.renderChatHistory();
        if (this.sessionId === historyId) this.newChat();
    }

    newChat() {
        if (this.isStreaming) {
            this.showNotification('请等待当前对话完成后再新建', 'warning');
            return;
        }
        this.saveCurrentChat();
        this.sessionId = this.generateSessionId();
        this.currentChatHistory = [];
        this.isCurrentChatFromHistory = false;
        if (this.chatMessages) this.chatMessages.innerHTML = '';
        if (this.messageInput) this.messageInput.value = '';
        this.checkAndSetCentered();
        this.updateUI();
    }

    async sendMessage() {
        if (this.isStreaming) return;
        const message = (this.messageInput?.value || '').trim();
        if (!message) return;

        this.addMessage('user', message, false, true);
        if (this.messageInput) this.messageInput.value = '';

        this.isStreaming = true;
        this.updateUI();

        try {
            if (this.currentMode === 'stream') {
                await this.sendStreamMessage(message);
            } else {
                await this.sendQuickMessage(message);
            }
        } catch (error) {
            this.addMessage('assistant', `抱歉，发送消息失败：${error.message || error}`, false, true);
        } finally {
            this.isStreaming = false;
            this.updateUI();
            this.saveCurrentChat();
        }
    }

    async sendQuickMessage(message) {
        const loading = this.addLoadingMessage('正在思考...');
        const res = await fetch(`${this.apiBaseUrl}/chat`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ Id: this.sessionId, Question: message }),
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        if (loading?.parentNode) loading.parentNode.removeChild(loading);

        if (data.code === 200 || data.message === 'success') {
            const answer = data?.data?.answer || '（无回复内容）';
            this.addMessage('assistant', answer, false, true);
        } else {
            throw new Error(data?.data?.errorMessage || data?.message || '请求失败');
        }
    }

    async sendStreamMessage(message) {
        const assistantEl = this.addLoadingMessage('正在回复...');
        const res = await fetch(`${this.apiBaseUrl}/chat_stream`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ Id: this.sessionId, Question: message }),
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);

        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';
        let full = '';
        const progressSteps = [];

        while (true) {
            const { done, value } = await reader.read();
            if (done) break;
            buffer += decoder.decode(value, { stream: true });
            const lines = buffer.split('\n');
            buffer = lines.pop() || '';

            for (const line of lines) {
                if (!line.startsWith('data:')) continue;
                const raw = line.slice(5).trim();
                if (!raw) continue;
                let msg;
                try { msg = JSON.parse(raw); } catch { continue; }

                if (msg.type === 'content') {
                    const chunk = String(msg.data || '');
                    const progressMatch = chunk.match(/^\[进度\]\s*(.+)$/);
                    if (progressMatch) {
                        const step = progressMatch[1].trim();
                        if (step && progressSteps[progressSteps.length - 1] !== step) {
                            progressSteps.push(step);
                        }
                    } else {
                        full += chunk;
                    }
                    this.updateLoadingMessage(assistantEl, { full, progressSteps });
                } else if (msg.type === 'done') {
                    if (msg.data?.answer) full = msg.data.answer;
                } else if (msg.type === 'error') {
                    throw new Error(msg.data || '流式请求失败');
                }
            }
        }

        this.finalizeLoadingMessage(assistantEl, full || '（无回复内容）');
    }

    addMessage(type, content, isStreaming = false, saveToHistory = true) {
        const msg = document.createElement('div');
        msg.className = `message ${type === 'user' ? 'user' : 'assistant'}`;

        const wrapper = document.createElement('div');
        wrapper.className = 'message-content-wrapper';

        const body = document.createElement('div');
        body.className = 'message-content';
        body.innerHTML = type === 'assistant' ? this.renderMarkdown(content) : this.escapeHtml(content);
        wrapper.appendChild(body);
        msg.appendChild(wrapper);

        this.chatMessages.appendChild(msg);
        this.highlightCodeBlocks(body);
        this.scrollToBottom();
        this.checkAndSetCentered();

        if (saveToHistory) {
            this.currentChatHistory.push({ type: type === 'assistant' ? 'assistant' : 'user', content, timestamp: new Date().toISOString() });
        }

        return msg;
    }

    addLoadingMessage(text) {
        return this.addMessage('assistant', text, true, false);
    }

    updateLoadingMessage(el, payload) {
        const body = el?.querySelector('.message-content');
        if (!body) return;
        if (typeof payload === 'string') {
            body.textContent = payload;
            this.scrollToBottom();
            return;
        }

        const full = String(payload?.full || '');
        const progressSteps = Array.isArray(payload?.progressSteps) ? payload.progressSteps : [];
        body.innerHTML = this.renderStreamingView(full, progressSteps);
        this.scrollToBottom();
    }

    renderStreamingView(fullText, progressSteps) {
        const progressHtml = progressSteps.length
            ? `
                <div class="stream-progress">
                    <div class="stream-progress-title">执行进度</div>
                    <ul class="stream-progress-list">
                        ${progressSteps.map((step) => `<li>${this.escapeHtml(step)}</li>`).join('')}
                    </ul>
                </div>
              `
            : '';

        const contentHtml = fullText
            ? `<div class="stream-content">${this.renderMarkdown(fullText)}</div>`
            : `<div class="stream-content stream-content-placeholder">正在生成内容...</div>`;

        return progressHtml + contentHtml;
    }

    finalizeLoadingMessage(el, text) {
        const body = el?.querySelector('.message-content');
        if (!body) return;
        body.innerHTML = this.renderMarkdown(text);
        this.highlightCodeBlocks(body);
        this.currentChatHistory.push({ type: 'assistant', content: text, timestamp: new Date().toISOString() });
        this.scrollToBottom();
    }

    renderMarkdown(content) {
        if (!content) return '';
        if (typeof marked === 'undefined') return this.escapeHtml(content);
        try { return marked.parse(content); } catch { return this.escapeHtml(content); }
    }

    highlightCodeBlocks(container) {
        if (typeof hljs === 'undefined' || !container) return;
        container.querySelectorAll('pre code').forEach((block) => hljs.highlightElement(block));
    }

    scrollToBottom() {
        if (this.chatMessages) this.chatMessages.scrollTop = this.chatMessages.scrollHeight;
    }

    escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    }

    handleFileSelect(event) {
        const file = event.target.files?.[0];
        if (!file) return;
        this.uploadFile(file);
    }

    async uploadFile(file) {
        const form = new FormData();
        form.append('file', file);

        this.showUploadOverlay(true, file.name);
        try {
            const res = await fetch(`${this.apiBaseUrl}/upload`, { method: 'POST', body: form });
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            const data = await res.json();
            if (data.code === 200 || data.message === 'success') {
                this.addMessage('assistant', `${file.name} 上传到知识库成功`, false, true);
            } else {
                throw new Error(data?.message || '上传失败');
            }
        } catch (error) {
            this.showNotification(`文件上传失败: ${error.message || error}`, 'error');
        } finally {
            if (this.fileInput) this.fileInput.value = '';
            this.showUploadOverlay(false);
            this.saveCurrentChat();
        }
    }

    showLoadingOverlay(show) {
        if (!this.loadingOverlay) return;
        this.loadingOverlay.style.display = show ? 'flex' : 'none';
        document.body.style.overflow = show ? 'hidden' : '';
    }

    showUploadOverlay(show, fileName = '') {
        if (!this.loadingOverlay) return;
        this.loadingOverlay.style.display = show ? 'flex' : 'none';
        const loadingText = this.loadingOverlay.querySelector('.loading-text');
        const loadingSubtext = this.loadingOverlay.querySelector('.loading-subtext');
        if (loadingText) loadingText.textContent = show ? '正在上传文件...' : '智能分析中，请稍候...';
        if (loadingSubtext) loadingSubtext.textContent = show ? `上传: ${fileName}` : '后端正在处理，请耐心等待';
        document.body.style.overflow = show ? 'hidden' : '';
    }

    showNotification(message, type = 'info') {
        const notification = document.createElement('div');
        const colors = { info: '#1a73e8', success: '#34a853', warning: '#fbbc04', error: '#ea4335' };
        notification.textContent = message;
        notification.style.cssText = `
            position: fixed; top: 20px; right: 20px; padding: 12px 16px; color: #fff;
            border-radius: 8px; z-index: 10000; max-width: 320px; font-weight: 500;
            background: ${colors[type] || colors.info};
        `;
        document.body.appendChild(notification);
        setTimeout(() => notification.remove(), 2500);
    }
}

document.addEventListener('DOMContentLoaded', () => {
    new SuperBizAgentApp();
});
