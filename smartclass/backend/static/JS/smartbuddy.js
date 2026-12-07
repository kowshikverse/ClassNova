(() => {
    const endpoint = '/api/smartbuddy/chat';
    const suggestions = {
        admin: ['Show student and faculty totals', "Summarize today's attendance", 'How many active classrooms?', 'Upcoming examinations'],
        faculty: ["What's on my schedule today?", "Summarize today's attendance", 'Give me a class summary'],
        student: ['What is my attendance?', 'Show my timetable for today', 'When is my next exam?', 'Any upcoming assignments?'],
    };
    const greeting = 'Hi! I’m SmartBuddy. Ask me about your SmartClass workspace.';

    function addMessage(list, role, text) {
        const bubble = document.createElement('div');
        bubble.className = `smartbuddy-message ${role === 'user' ? 'is-user' : 'is-assistant'}`;
        bubble.textContent = text;
        list.append(bubble);
        list.scrollTop = list.scrollHeight;
        return bubble;
    }

    function install(data) {
        if (document.querySelector('.smartbuddy')) return;
        const role = data.role || 'student';
        const root = document.createElement('section');
        root.className = 'smartbuddy';
        root.innerHTML = `
            <button class="smartbuddy-launch" type="button" aria-label="Open SmartBuddy assistant" aria-expanded="false">
                <span class="smartbuddy-launch-spark">✦</span><span class="smartbuddy-launch-label">Ask SmartBuddy</span>
            </button>
            <div class="smartbuddy-panel" role="dialog" aria-label="SmartBuddy assistant" aria-modal="false">
                <header class="smartbuddy-header">
                    <div class="smartbuddy-brand-mark">✳</div>
                    <div class="smartbuddy-heading"><strong>SmartBuddy</strong><span><i></i> Your ${role} assistant</span></div>
                    <button class="smartbuddy-clear" type="button" title="Clear conversation">Clear</button>
                    <button class="smartbuddy-close" type="button" aria-label="Close SmartBuddy">×</button>
                </header>
                <div class="smartbuddy-intro"><span class="smartbuddy-greeting-icon">✦</span><div><b>A little help, right on time.</b><p>Ask about your SmartClass day. I’ll find the answer.</p></div></div>
                <div class="smartbuddy-history" aria-live="polite" aria-relevant="additions text"></div>
                <div class="smartbuddy-suggestions" aria-label="Suggested questions"></div>
                <form class="smartbuddy-form"><label class="smartbuddy-sr-only" for="smartbuddy-input">Message SmartBuddy</label><input id="smartbuddy-input" name="message" maxlength="1000" autocomplete="off" placeholder="Ask me anything…" required><button type="submit" aria-label="Send message">↗</button></form>
                <div class="smartbuddy-footnote">YOUR SMARTCLASS SIDEKICK <span>✳</span></div>
            </div>`;
        document.body.append(root);
        const panel = root.querySelector('.smartbuddy-panel');
        const launcher = root.querySelector('.smartbuddy-launch');
        const history = root.querySelector('.smartbuddy-history');
        const form = root.querySelector('.smartbuddy-form');
        const input = form.elements.message;
        const submit = form.querySelector('button');
        const quick = root.querySelector('.smartbuddy-suggestions');

        function show() {
            root.classList.add('is-open');
            launcher.setAttribute('aria-expanded', 'true');
            window.setTimeout(() => input.focus(), 180);
        }
        function hide() {
            root.classList.remove('is-open');
            launcher.setAttribute('aria-expanded', 'false');
            launcher.focus();
        }
        function renderHistory(messages) {
            history.replaceChildren();
            if (!messages.length) addMessage(history, 'assistant', greeting);
            messages.forEach(message => addMessage(history, message.role, message.message));
        }

        launcher.addEventListener('click', () => root.classList.contains('is-open') ? hide() : show());
        root.querySelector('.smartbuddy-close').addEventListener('click', hide);
        root.querySelector('.smartbuddy-clear').addEventListener('click', async () => {
            root.classList.add('is-loading');
            try {
                const result = await API.del(endpoint);
                if (result?.error) throw new Error(result.error);
                renderHistory([]);
            } catch (error) {
                addMessage(history, 'assistant', error.message || 'I couldn’t clear the conversation. Please try again.');
            } finally {
                root.classList.remove('is-loading');
            }
        });

        (suggestions[role] || suggestions.student).forEach(question => {
            const button = document.createElement('button');
            button.type = 'button';
            button.textContent = question;
            button.addEventListener('click', () => { input.value = question; form.requestSubmit(); });
            quick.append(button);
        });

        form.addEventListener('submit', async event => {
            event.preventDefault();
            const message = input.value.trim();
            if (!message || root.classList.contains('is-loading')) return;
            addMessage(history, 'user', message);
            input.value = '';
            input.disabled = true;
            submit.disabled = true;
            root.classList.add('is-loading');
            const typing = document.createElement('div');
            typing.className = 'smartbuddy-message is-assistant smartbuddy-typing';
            typing.setAttribute('aria-label', 'SmartBuddy is thinking');
            typing.innerHTML = '<i></i><i></i><i></i>';
            history.append(typing);
            history.scrollTop = history.scrollHeight;
            try {
                const result = await API.post(endpoint, { message });
                typing.remove();
                if (result?.error) addMessage(history, 'assistant', result.error);
                else addMessage(history, 'assistant', result.answer || 'I couldn’t find an answer just now. Please try again.');
            } catch {
                typing.remove();
                addMessage(history, 'assistant', 'I’m having trouble connecting. Check your connection and try again.');
            } finally {
                input.disabled = false;
                submit.disabled = false;
                root.classList.remove('is-loading');
                input.focus();
            }
        });
        document.addEventListener('keydown', event => { if (event.key === 'Escape' && root.classList.contains('is-open')) hide(); });
        renderHistory(Array.isArray(data.messages) ? data.messages : []);
    }

    document.addEventListener('DOMContentLoaded', async () => {
        try {
            const data = await API.get(endpoint);
            if (data?.error) return;
            install(data || {});
        } catch (error) {
            console.error('SmartBuddy could not start:', error);
        }
    });
})();
