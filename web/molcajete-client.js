/**
 * Molcajete Web Client — Clean ES6+ Guacamole wire protocol & WebSocket tunnel.
 */
export class MolcajeteProtocol {
  static encode(opcode, ...args) {
    const parts = [opcode, ...args].map((v) => {
      const s = String(v);
      return `${Array.from(s).length}.${s}`;
    });
    return `${parts.join(',')};`;
  }

  static parse(buffer) {
    const instructions = [];
    let pos = 0;
    while (pos < buffer.length) {
      const elements = [];
      let cur = pos;
      let complete = false;

      while (cur < buffer.length) {
        const dot = buffer.indexOf('.', cur);
        if (dot === -1) break;
        const len = parseInt(buffer.slice(cur, dot), 10);
        if (Number.isNaN(len)) throw new Error('Invalid instruction length');

        const chars = Array.from(buffer.slice(dot + 1));
        if (chars.length < len + 1) break;

        const val = chars.slice(0, len).join('');
        const delim = chars[len];
        elements.push(val);
        cur = dot + 1 + val.length + 1;

        if (delim === ';') {
          complete = true;
          break;
        }
        if (delim !== ',') throw new Error(`Unexpected delimiter: ${delim}`);
      }

      if (!complete) break;
      instructions.push({ opcode: elements[0], args: elements.slice(1) });
      pos = cur;
    }
    return { instructions, rest: buffer.slice(pos) };
  }
}

export class MolcajeteClient {
  constructor(wsUrl) {
    this.wsUrl = wsUrl;
    this.ws = null;
    this.buffer = '';
    this.onInstruction = () => {};
  }

  connect(protocol = 'rdp') {
    this.ws = new WebSocket(this.wsUrl);
    this.ws.onopen = () => {
      this.send('select', protocol);
    };
    this.ws.onmessage = (ev) => {
      this.buffer += ev.data;
      const { instructions, rest } = MolcajeteProtocol.parse(this.buffer);
      this.buffer = rest;
      for (const inst of instructions) this.onInstruction(inst);
    };
  }

  send(opcode, ...args) {
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(MolcajeteProtocol.encode(opcode, ...args));
    }
  }
}
