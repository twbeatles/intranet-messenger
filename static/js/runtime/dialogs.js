/**
 * 네이티브 <dialog> 헬퍼
 * 열기/닫기, 확인·입력 대화상자, 키보드 활성화(data-kbd-click)를 담당합니다.
 */
(function () {
    var stack = [];

    function resolveDialog(target) {
        return typeof target === 'string' ? document.getElementById(target) : target;
    }

    function openModal(target) {
        var dialog = resolveDialog(target);
        if (!dialog || dialog.open) return;
        dialog.showModal();
        stack.push(dialog);
    }

    function closeModal(target) {
        var dialog = resolveDialog(target);
        if (dialog && dialog.open) dialog.close();
    }

    /** 가장 위에 열린 모달 (토스트가 그 안에 표시되어야 가려지지 않음) */
    function getTopModal() {
        return stack.length ? stack[stack.length - 1] : null;
    }

    // close 이벤트는 버블링되지 않으므로 캡처 단계에서 받는다.
    document.addEventListener('close', function (e) {
        var index = stack.indexOf(e.target);
        if (index === -1) return;
        stack.splice(index, 1);
        var toasts = e.target.querySelector('.toast-container');
        if (toasts) (getTopModal() || document.body).appendChild(toasts);
    }, true);

    // 바깥(배경) 클릭 닫기. 안에서 시작한 드래그가 밖에서 끝나는 경우는 무시한다.
    var pressedTarget = null;
    document.addEventListener('pointerdown', function (e) { pressedTarget = e.target; });
    document.addEventListener('click', function (e) {
        var el = e.target;
        if (el instanceof HTMLDialogElement && el === pressedTarget && el.hasAttribute('data-light-dismiss')) {
            closeModal(el);
        }
    });

    // role="button" 비-네이티브 요소의 Enter/Space 활성화
    document.addEventListener('keydown', function (e) {
        if (e.key !== 'Enter' && e.key !== ' ') return;
        var el = e.target;
        if (!(el instanceof HTMLElement) || !el.hasAttribute('data-kbd-click')) return;
        e.preventDefault();
        el.click();
    });

    function buildDialog(options) {
        var dialog = document.createElement('dialog');
        dialog.className = 'ui-dialog';
        dialog.setAttribute('aria-labelledby', 'uiDialogTitle');

        var form = document.createElement('form');
        form.method = 'dialog';

        var title = document.createElement('h2');
        title.id = 'uiDialogTitle';
        title.textContent = options.title;
        form.appendChild(title);

        if (options.message) {
            var message = document.createElement('p');
            message.id = 'uiDialogMessage';
            message.textContent = options.message;
            dialog.setAttribute('aria-describedby', message.id);
            form.appendChild(message);
        }

        var actions = document.createElement('div');
        actions.className = 'ui-dialog-actions';

        var cancel = document.createElement('button');
        cancel.type = 'button';
        cancel.className = 'btn btn-secondary';
        cancel.textContent = options.cancelLabel || '취소';
        cancel.addEventListener('click', function () { dialog.close(''); });

        var confirmBtn = document.createElement('button');
        confirmBtn.value = 'ok';
        confirmBtn.className = 'btn ' + (options.danger ? 'btn-danger' : 'btn-primary');
        confirmBtn.textContent = options.confirmLabel || '확인';

        actions.appendChild(cancel);
        actions.appendChild(confirmBtn);
        dialog.appendChild(form);

        return { dialog: dialog, form: form, actions: actions, cancel: cancel, confirm: confirmBtn };
    }

    function runDialog(parts, getValue) {
        return new Promise(function (resolve) {
            parts.form.appendChild(parts.actions);
            document.body.appendChild(parts.dialog);
            parts.dialog.addEventListener('close', function () {
                var confirmed = parts.dialog.returnValue === 'ok';
                var value = getValue(confirmed);
                parts.dialog.remove();
                resolve(value);
            });
            openModal(parts.dialog);
        });
    }

    /**
     * @param {{title:string, message?:string, confirmLabel?:string, danger?:boolean}} options
     * @returns {Promise<boolean>}
     */
    function uiConfirm(options) {
        var parts = buildDialog(options);
        // 파괴적 동작은 안전한 선택(취소)에 초기 포커스를 둔다.
        (options.danger ? parts.cancel : parts.confirm).autofocus = true;
        return runDialog(parts, function (confirmed) { return confirmed; });
    }

    /**
     * @param {{title:string, message?:string, label:string, value?:string, type?:string,
     *          multiline?:boolean, autocomplete?:string, confirmLabel?:string, danger?:boolean}} options
     * @returns {Promise<string|null>} 취소하면 null
     */
    function uiPrompt(options) {
        var parts = buildDialog(options);
        var label = document.createElement('label');
        label.htmlFor = 'uiDialogInput';
        label.textContent = options.label;

        var input = document.createElement(options.multiline ? 'textarea' : 'input');
        input.id = 'uiDialogInput';
        input.required = true;
        input.autofocus = true;
        if (!options.multiline) input.type = options.type || 'text';
        if (options.autocomplete) input.setAttribute('autocomplete', options.autocomplete);
        input.value = options.value || '';

        if (options.multiline) {
            input.addEventListener('keydown', function (e) {
                if (e.key !== 'Enter' || e.shiftKey) return;
                e.preventDefault();
                if (e.isComposing || e.keyCode === 229) return;
                parts.form.requestSubmit(parts.confirm);
            });
        }

        parts.form.appendChild(label);
        parts.form.appendChild(input);
        return runDialog(parts, function (confirmed) { return confirmed ? input.value : null; });
    }

    window.openModal = openModal;
    window.closeModal = closeModal;
    window.getTopModal = getTopModal;
    window.uiConfirm = uiConfirm;
    window.uiPrompt = uiPrompt;

    /** 아이콘 스프라이트(partials/icons.html)를 참조하는 SVG 마크업. */
    function uiIcon(name) {
        return '<svg class="icon" aria-hidden="true"><use href="#i-' + name + '"/></svg>';
    }

    /** 팝업 메뉴의 방향키/Home/End 이동과 Esc/Tab 닫기. */
    function bindMenuKeys(menu, close) {
        menu.addEventListener('keydown', function (e) {
            var items = Array.from(menu.querySelectorAll('button'));
            var index = items.indexOf(document.activeElement);
            var next;

            if (e.key === 'ArrowDown') next = items[(index + 1) % items.length];
            else if (e.key === 'ArrowUp') next = items[(index - 1 + items.length) % items.length];
            else if (e.key === 'Home') next = items[0];
            else if (e.key === 'End') next = items[items.length - 1];
            else if (e.key === 'Escape' || e.key === 'Tab') {
                e.preventDefault();
                e.stopPropagation();
                close();
                return;
            } else return;

            e.preventDefault();
            next.focus();
        });
    }

    window.uiIcon = uiIcon;
    window.bindMenuKeys = bindMenuKeys;
})();
