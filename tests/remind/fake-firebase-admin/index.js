// fake firebase-admin: in-memory family data from FAKE_STATE, logs every write and message
const st = JSON.parse(process.env.FAKE_STATE);
const docs = { progress:Object.assign({ s:JSON.stringify(st.S) }, st.words != null ? { words:st.words } : {}), prizenotes:Object.assign({ sent:st.sent }, st.leaderOnly ? { leaderOnly:true } : {}) };
const fam = { id:'testfam', collection:(c) => c === 'tokens'
  ? { get: async () => ({ docs:[{ data:() => ({ grownup:true, t:'TOKEN-G' }) }, { data:() => ({ t:'TOKEN-KID' }) }] }) }
  : { doc:(id) => ({ get: async () => ({ data:() => docs[id] }), set: async (v) => { docs[id] = v; console.log('WRITE', id, JSON.stringify(v)); } }) } };
export default {
  initializeApp(){}, credential:{ cert:() => ({}) },
  firestore:() => ({ collection:() => ({ listDocuments: async () => [fam] }) }),
  messaging:() => ({ send: async (m) => console.log('SEND to', m.token, '|', m.data.body) }),
};
